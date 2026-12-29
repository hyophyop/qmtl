"""Replay accepted and finished reads, blocking a reply until the other run is read."""

from __future__ import annotations

import asyncio
import json
import secrets
import subprocess
import threading
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import perf_counter_ns

from qmtl import AsyncSession, Failure, Session
from qmtl_runtime.transport import encode


@contextmanager
def connected(profile, asynchronous):
    with ExitStack() as stack:
        if asynchronous:
            loop = stack.enter_context(asyncio.Runner())
            invoke = loop.run
            session = invoke(AsyncSession.connect(profile))
            stack.callback(lambda: invoke(session.close()))
        else:
            session = stack.enter_context(Session.connect(profile))

            def invoke(value):
                return value

        yield session.world("paper"), invoke


def python_client(profile, tokens, asynchronous):
    with connected(profile, asynchronous) as (world, invoke):
        a, b = (invoke(world.reopen(saved)) for saved in tokens)

        def sample(run, timeout, stage=None):
            try:
                observed = invoke(run.wait(timeout=timeout, stage=stage))
                return [observed.run, observed.summary()["stage"]]
            except Failure as error:
                if error.code == "timeout":
                    return [error.code, error.stage, error.context]
                return error.code

        reads = [sample(a, 0), sample(a, 0, "accepted"), sample(a, 10)]
        start = perf_counter_ns()
        reads.append(sample(a, 0.75))
        elapsed = perf_counter_ns() - start
        reads.extend([sample(b, 0), sample(a, 10)])
        if asynchronous:
            try:
                invoke(asyncio.wait_for(a.wait(), timeout=0.75))
            except TimeoutError:
                pass
            else:
                raise AssertionError("the withheld observation was not cancelled")
            reads.extend([sample(b, 0), sample(a, 0)])
        return dict(reads=reads, slow_ns=elapsed)


@contextmanager
def peer(path, script):
    """Only serve the scripted reads. No connection or credential to the real owner."""
    entries = iter(script)
    errors = []
    calls = []
    released = {gate: threading.Event() for _, _, gate in script if gate > 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            gate = 0
            try:
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                expected, reply, gate = next(entries)
                assert json.loads(raw) == expected
                payload = encode(reply)
                calls.append([len(raw), len(payload), gate])
                if gate > 0:
                    # Expiry must let the client read B while A is still outstanding.
                    assert released[gate].wait(12), "wait did not return before the next read"
                elif gate < 0:
                    released[-gate].set()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                if gate <= 0:
                    errors.append("unexpected disconnect")
            except Exception as exc:
                errors.append(type(exc).__name__)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = False
        health = script[0][1]["value"]
        config = dict(
            mode=health["mode"],
            project=health["project"],
            token=secrets.token_hex(32),
            gateway=f"http://127.0.0.1:{server.server_port}",
        )
        path.write_bytes(encode(config))
        path.chmod(0o600)
        thread = threading.Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        try:
            yield calls
        finally:
            server.shutdown()
            thread.join()
            path.unlink()
    assert not errors, errors
    assert next(entries, None) is None and len(calls) == len(script)


def check_waits(folder, rust, channel, runs, paused):
    a, b = runs
    tokens = [str(run.reference()) for run in runs]
    health = dict(op="health")
    first, second = (dict(op="lookup", run=run.run) for run in runs)
    done, other = (dict(ok=True, value=channel.call(op)) for op in [first, second])
    pending = dict(ok=True, value=paused)
    denied = Failure("read_revoked", stage="world").response()
    expired = ["timeout", "wait", dict(request_id=a.request_id, run=a.run)]
    finished = [a.run, "reconciled"]
    independent = [b.run, "reconciled"]
    base = [
        (health, dict(ok=True, value=channel.call(health)), 0),
        (first, done, 0),
        (second, other, 0),
        (first, pending, 0),
        (first, pending, 0),
        (first, denied, 0),
        (first, done, 1),
        (second, other, -1),
        (first, done, 0),
    ]
    cancellation = [(first, done, 2), (second, other, -2), (first, done, 0)]
    for language in ("python", "rust"):
        for asynchronous in (False, True):
            script = base + (cancellation if asynchronous else [])
            profile = folder / "observation.json"
            with peer(profile, script) as calls:
                if language == "python":
                    report = python_client(profile, tokens, asynchronous)
                else:
                    command = "wait_async" if asynchronous else "wait"
                    client = subprocess.run(
                        [rust, profile, command, "batch"],
                        input=encode(tokens),
                        capture_output=True,
                        check=True,
                        timeout=45,
                    )
                    report = json.loads(client.stdout)
            expected = [
                expired,
                [a.run, "accepted"],
                "read_revoked",
                expired,
                independent,
                finished,
            ]
            if asynchronous:
                expected.extend([independent, finished])
            assert report["reads"] == expected, report
            assert not list(folder.glob(".qmtl-requests-*"))
            print(
                json.dumps(
                    dict(
                        stage="wait_deadline",
                        language=language,
                        asynchronous=asynchronous,
                        limit_ms=750,
                        slow_ns=report["slow_ns"],
                        lookups=len(calls) - 1,
                        request_bytes=sum(x for x, _, _ in calls),
                        available_reply_bytes=sum(y for _, y, gate in calls if gate <= 0),
                        withheld_bytes=sum(y for _, y, gate in calls if gate > 0),
                        changes=0,
                        trade=False,
                    )
                ),
                flush=True,
            )
