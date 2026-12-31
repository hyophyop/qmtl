"""Keep four installed clients connected while restarting or restoring a paper project."""

from __future__ import annotations

import asyncio
import json
import selectors
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

from installed_rechecked_commands import check_rechecked
from installed_recording_restarts import check_restarts
from installed_recording_summary import verify as check_recording_summary
from installed_comparison_state import check_comparison_state
from installed_run_commands import check_commands
from installed_run_progress import check_progress
from installed_run_reference import Readers
from installed_output_receipts import check_output_receipts
from installed_wait_deadline import check_waits
from qmtl import AsyncSession, Failure, Quotes, Session, simulate, worker
from qmtl_runtime.deployment import Deployment, Project
from qmtl_runtime.owner import kernel_path, profile
from qmtl_runtime.transport import encode


def descriptor(folder, owner):
    folder.mkdir(mode=0o700)
    path = folder / "paper.json"
    path.write_bytes(encode(profile(owner.client(), owner.mode)))
    path.chmod(0o600)
    return path


def python_checks(held, invoke):
    def check(operation):
        try:
            value = invoke(operation())
        except Failure as error:
            if error.code == "outcome_unknown":
                return [error.code, error.context]
            return error.code
        return (value if isinstance(value, dict) else value.summary())["stage"]

    def observe():
        return [
            check(held.status),
            check(held.result),
            check(held.trace),
            check(lambda: held.wait(stage="accepted", timeout=0)),
            check(held.resume),
        ]

    return held.run, observe


def read(client):
    with selectors.DefaultSelector() as selector:
        selector.register(client.stdout, selectors.EVENT_READ)
        if not selector.select(timeout=40):
            raise TimeoutError("Waiting for a held Rust run")
    line = client.stdout.readline()
    if not line:
        raise RuntimeError("Rust observer closed without a result")
    return json.loads(line)


@contextmanager
def rust_checks(binary, path, mode, key):
    with subprocess.Popen(
        [binary, path, mode, key], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as client:

        def command(name):
            client.stdin.write(name + b"\n")
            client.stdin.flush()
            return read(client)

        try:
            yield read(client)["held"], lambda: command(b"observe")
            assert command(b"close") == {"closed": True}
            assert client.wait(timeout=10) == 0
        finally:
            if client.poll() is None:
                client.kill()


@contextmanager
def held_clients(path, rust, originals):
    with ExitStack() as stack:
        sync = stack.enter_context(Session.connect(path))
        event_loop = stack.enter_context(asyncio.Runner())
        run = event_loop.run
        client = run(AsyncSession.connect(path))
        stack.callback(lambda: run(client.close()))
        a, b, c, d = (original.request_id for original in originals)
        results = [
            python_checks(sync.world("paper").lookup(a), lambda value: value),
            python_checks(run(client.world("paper").lookup(b)), run),
            stack.enter_context(rust_checks(rust, path, "held", c)),
            stack.enter_context(rust_checks(rust, path, "held_async", d)),
        ]
        assert [key for key, _ in results] == [original.run for original in originals]
        yield [check for _, check in results]


def submissions(owner, world, keys):
    owner.operate("gateway", dict(op="hold_stage", stage="accepted"))
    maker = Quotes("X", 5, 12, 2, 1)
    runs = [
        world.submit(maker, data="day1@7", request_id=key, action=simulate, placement=worker)
        for key in keys
    ]
    owner.operate("gateway", dict(op="hold_stage", stage=None))
    assert all(run.status()["stage"] == "accepted" for run in runs)
    return runs


def check_steps(case, observed, expected, key):
    initial, answer, final = expected["steps"][case]
    if answer == "outcome_unknown":
        answer = [answer, {"request_id": key}]
    assert observed == [initial] * 4 + [answer], (case, observed)
    return final


def restart(owner, path, rust, expected):
    # Use separate runs for the four explicit resumption attempts.
    with Session.connect(path) as session:
        originals = submissions(owner, session.world("paper"), [f"retry{i}" for i in range(8)])
        paused = owner.client().call(dict(op="lookup", run=originals[0].run))
        with (
            held_clients(path, rust, originals[:4]) as ready,
            held_clients(path, rust, originals[4:]) as lost,
        ):
            owner.stop("gateway", crash=True)
            owner.start("gateway")
            for i, (handle, check) in enumerate(zip(originals, ready + lost, strict=True)):
                case = "restart" if i < 4 else "lost"
                if case == "lost":
                    owner.operate(
                        "gateway",
                        dict(
                            op="lose_response",
                            request_id=handle.request_id,
                            fault=dict(operation="resume", missing=1),
                        ),
                    )
                final = check_steps(case, check(), expected, handle.request_id)
                if case == "lost":
                    counts = owner.operate("gateway", dict(op="lose_response", fault="finish"))
                    assert counts["matches"] == expected["manual_resumes"]
                assert handle.status()["stage"] == final
                assert session.world("paper").lookup(handle.request_id).receipt == handle.receipt
        folder = path.parent / "waits"
        folder.mkdir(mode=0o700)
        check_waits(folder, rust, owner.client(), originals[:2], paused)
        check_rechecked(folder, rust, owner.client(), session.world("paper"))
        check_recording_summary(folder, rust, owner, session.world("paper"))
        check_progress(
            folder,
            rust,
            owner.client(),
            session.world("paper"),
            Path(__file__).with_name("run_progress.json"),
        )
        check_commands(folder, rust, owner.client(), session.world("paper"))
        check_comparison_state(folder, rust, owner.client(), session.world("paper"))
        check_output_receipts(folder, rust, owner, session.world("paper"))
        check_restarts(folder, rust, owner, session.world("paper"))


def assert_unchanged(owner, handle, before, expected):
    assert handle.result() == before
    assert before["stage"] == "accepted" and not before["trading"] and not before["orders"]

    # The restored project contains exactly one unstarted submission. A withdrawal
    # needs its own receipt, and no recorded work can precede a paper job.
    def ledger(role):
        uri = (owner.data / role / "state.sqlite").as_uri()
        return closing(sqlite3.connect(f"{uri}?mode=ro", uri=True))

    with ledger("gateway") as gateway:
        rows = gateway.execute("select request_id, run from receipts").fetchall()
        assert (handle.request_id, handle.run) in rows
    with ledger("dag") as dag:
        effects = dict(
            rows=dag.execute("select count(*) from paper_frames").fetchone()[0],
            commands=dag.execute("select count(*) from paper_commands").fetchone()[0],
            withdrawals=len(rows) - 1,
            obligations=dag.execute("select count(*) from paper_jobs").fetchone()[0],
        )
        assert effects == expected["stale_effects"], effects


def restore(root, rust, contract, references):
    wanted = contract["expected"]
    key = contract["input"]["same"]["id"]
    original = root / "original"
    original.mkdir(mode=0o700)
    Project.create(original, "paper-recovery")
    initial = root / "initial"
    shutil.copytree(original, initial)
    options = dict(mode="distributed", diagnostics=True)
    with ExitStack() as keep:
        with Deployment(original, kernel_path(), **options) as owner:
            path = descriptor(root / "first", owner)
            addresses = owner.addresses.copy()
            restart(owner, path, rust, wanted)
            with Session.connect(path) as session:
                (held,) = submissions(owner, session.world("paper"), [key])
            readers = Readers(descriptor(root / "reader", owner), rust, references)
            saved = readers.save(held)
            owner.stop("gateway", crash=True)
            owner.start("gateway")
            readers.restart(saved)
            checks = keep.enter_context(held_clients(path, rust, [held] * 4))

        # Restore the pre-submission project, including the same credentials and addresses.
        with Deployment(initial, kernel_path(), addresses=addresses, **options) as owner:
            fresh = descriptor(root / "second", owner)
            with Session.connect(fresh) as session:
                world = session.world("paper")
                readers.absent(saved)
                for check in checks:
                    assert check_steps("absent", check(), wanted, key) is None
                try:
                    world.lookup(key)
                except Failure as error:
                    assert error.code == "not_found"
                else:
                    raise AssertionError("A stale handle republished its request")
                (replacement,) = submissions(owner, world, [key])
                assert held.run != replacement.run
                for field in ("request_id", "action", "binding", "plan", "graph"):
                    assert held.receipt[field] == replacement.receipt[field]
                before = replacement.result()
                current = readers.save(replacement)
                readers.restored(saved, current)
                for check in checks:
                    assert check_steps("restore", check(), wanted, key) == before["stage"]
                    assert_unchanged(owner, replacement, before, wanted)

                def permission(allowed):
                    owner.operate(
                        "world", dict(op="permission", read=allowed, subject="researcher")
                    )

                permission(False)
                readers.revoked(saved, current)
                for check in checks:
                    assert check_steps("denied", check(), wanted, key) == before["stage"]
                permission(True)
                assert_unchanged(owner, replacement, before, wanted)
                readers.resume(current)
                assert replacement.status()["stage"] == "reconciled"


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions are required")
    binary, fixture, references = sys.argv[1:]
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        restore(
            Path(folder),
            binary,
            json.loads(Path(fixture).read_bytes()),
            json.loads(Path(references).read_bytes()),
        )
    print(json.dumps(dict(stage="accepted_run", paths=4, cases=5, lost=4, trade=False)))
    print(
        json.dumps(dict(stage="run_reference", paths=4, cases=7, transfer_bytes=105, trade=False))
    )
