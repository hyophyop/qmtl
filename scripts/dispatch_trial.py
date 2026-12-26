"""Interrupt the recording sender at real pipe and persistence boundaries."""

from __future__ import annotations

import argparse
import os
import selectors
from contextlib import ExitStack, contextmanager
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Event
from time import perf_counter_ns

from qmtl_runtime.dispatch import Authority, Journal, command_record, recoverable
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import decode, encode

from .dispatch_cases import case, config, prepared, record, reference, request, send, wait_cases


def first_difference(expected, actual):
    for i, (left, right) in enumerate(zip(expected, actual), 1):
        if left != right:
            return {"row": i, "expected": left, "actual": right}
    if len(expected) != len(actual):
        return {"row": min(len(expected), len(actual)) + 1, "lengths": [len(expected), len(actual)]}
    return None


def same(expected, actual):
    difference = first_difference(expected, actual)
    if difference:
        raise RuntimeError(difference)


def delayed_record(path, payload, waiting, release):
    # A slow preparation must not hold the account writer or prevent receipt
    # of a withdrawal. This tentative file cannot be used as a consumption.
    with path.open("xb") as target:
        target.write(payload)
        waiting.set()
        if not release.wait(10):
            raise TimeoutError("preparation did not resume")
        target.flush()
        os.fsync(target.fileno())
    return perf_counter_ns()


def wait_trial(root, kernel_path):
    results = {}
    with Kernel(kernel_path) as kernel, ThreadPoolExecutor(max_workers=1) as writer:
        for name, settings, head, changes, attempt, reason in wait_cases():
            waiting, release = Event(), Event()
            with Journal(root / f"{name}.db", kernel_path, settings, create=True) as journal:
                prefix = record(journal, head)
                begin = perf_counter_ns()
                future = writer.submit(
                    delayed_record, root / f"{name}.intent", encode(attempt), waiting, release
                )
                try:
                    if not waiting.wait(5):
                        raise TimeoutError("no preparation")
                    changed = record(journal, changes, 1 + len(head))
                    applied = perf_counter_ns()
                finally:
                    release.set()
                prepared_at = future.result()
                final = journal.apply("dispatch", attempt)
                committed = perf_counter_ns()
                original = [x.frame for x in prefix + changed + [final]]
                same(reference(kernel, settings, head + changes + [attempt]), original)
                evidence = journal.read()
                same(original, evidence.frames)
                if final.frame.get("reason") != reason or (final.outbound is None) != (
                    reason is not None
                ):
                    raise RuntimeError({"name": name, "receipt": final.frame})
                with _pair() as (sender, receiver):
                    if final.outbound:
                        sender.sendall(final.outbound)
                    sender.shutdown(socket.SHUT_WR)
                    wire = read_all(receiver)
                if wire != (final.outbound or b""):
                    raise RuntimeError("recording mismatch")
                results[name] = {
                    "reason": reason,
                    "consumed": int(final.frame["result"] == "consumed"),
                    "bytes": len(wire),
                    "reserved": final.frame["reserved"],
                    "elapsed_ns": [applied - begin, prepared_at - begin, committed - begin],
                }
    return results


def read_all(receiver):
    return b"".join(iter(lambda: receiver.recv(4096), b""))


def interrupt_inputs(point):
    if point in ("after_commit", "after_first", "after_write"):
        from .action_cases import episode

        trial = episode("hedge")
        start = next(i for i, (key, _) in enumerate(trial.events) if key == "X")
        return trial.config, trial.events[:start], trial.events[start : start + 3]
    order = request()
    prior = tuple((f"e{i}", item) for i, item in enumerate(prepared(order), 1))
    return config(), prior, (("open", send(order)),)


def child(kernel_path, db, fd, point, authority):
    # Killed by the controlling process while blocked on a separate pipe.
    settings, _, offered = interrupt_inputs(point)
    with (
        socket.socket(fileno=fd) as sender,
        Journal(db, kernel_path, settings, location=authority) as journal,
    ):
        result = (
            journal.apply_ready(offered)[-1] if len(offered) > 1 else journal.apply(*offered[0])
        )
        if not result.outbound:
            raise RuntimeError("open must be new")
        payload = result.outbound
        if point == "partial_write":
            sender.sendall(payload[: len(payload) // 2])
        elif point == "after_first":
            sender.sendall(payload[:1])
        elif point in ("accepted_reply_lost", "after_write"):
            sender.sendall(payload)
        elif point not in ("before_first_byte", "after_commit"):
            raise ValueError(point)
        print(len(payload), flush=True)
        if sys.stdin.buffer.read(1):
            raise RuntimeError("unexpected continuation")


@contextmanager
def _pair():
    with ExitStack() as stack:
        sender, receiver = socket.socketpair()
        stack.enter_context(sender)
        stack.enter_context(receiver)
        receiver.settimeout(10)
        yield sender, receiver


def crash_trial(root, kernel_path, point, authority=Authority.SENDER):
    db = root / f"{authority.value}-{point}.db"
    settings, seed, offered = interrupt_inputs(point)
    with Journal(db, kernel_path, settings, create=True, location=authority) as journal:
        for key, event in seed:
            journal.apply(key, event)
    with _pair() as (sender, receiver):
        cmd = [
            sys.executable,
            "-m",
            "scripts.dispatch_trial",
            "--sender",
            str(sender.fileno()),
            "--sync",
            authority.value,
            "--point",
            point,
            "--database",
            db,
            "--kernel",
            kernel_path,
        ]
        with subprocess.Popen(
            cmd, pass_fds=(sender.fileno(),), stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as proc:
            sender.close()
            try:
                with selectors.DefaultSelector() as poll:
                    poll.register(proc.stdout, selectors.EVENT_READ)
                    if not poll.select(10):
                        raise TimeoutError(point)
                full = int(proc.stdout.readline())
                length = {
                    "partial_write": full // 2,
                    "before_first_byte": 0,
                    "accepted_reply_lost": full,
                    "after_commit": 0,
                    "after_first": 1,
                    "after_write": full,
                }[point]
                wire = b""
                while len(wire) < length:
                    received = receiver.recv(length - len(wire))
                    if not received:
                        raise RuntimeError("short transmission")
                    wire += received
                if length == full:
                    accepted = decode(wire)
                    if not accepted["consumed"]:
                        raise RuntimeError("unauthorized mock")
                    # Receiver has accepted the complete command. Never return an acknowledgement.
                stop = perf_counter_ns()
            finally:
                proc.kill()
                proc.wait(timeout=5)
            if proc.returncode != -9 or read_all(receiver):
                raise RuntimeError("incorrect interruption")
    terminated = perf_counter_ns()
    with Journal(db, kernel_path, settings, location=authority) as restored:
        prefix = restored.read()
        recovered = recoverable(prefix.frames[-1])
        original = command_record(prefix.frames[-1])
        restored_at = perf_counter_ns()
        if prefix.keys != tuple(key for key, _ in (*seed, *offered)):
            raise RuntimeError("incomplete recording")
        for i in range(len(offered)):
            (replayed,) = restored.apply_ready(offered[i:])
            if (
                not replayed.duplicate
                or replayed.outbound
                or replayed.frame != prefix.frames[len(seed) + i]
            ):
                raise RuntimeError("duplicate prefix changed")
        different_key = restored.apply("late", offered[-1][1])
        end = perf_counter_ns()
        if different_key.outbound:
            raise RuntimeError("repeated dispatch")
        if different_key.frame.get("reason") != "already_consumed":
            raise RuntimeError(different_key.frame)
        if wire != encode(original)[:length]:
            raise RuntimeError("recovery diverged from sent content")
        return {
            "interruption": point,
            "new_entries": len(prefix.keys) - len(seed),
            "bytes": length,
            "full": full,
            "resends": 0,
            "restored": recovered,
            "consumption": original,
            "elapsed_ns": [terminated - stop, restored_at - stop, end - stop],
        }


def experiment(kernel):
    data, _ = case("dispatch_recovery")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        return {
            "waiting": wait_trial(root, kernel),
            "process": [crash_trial(root, kernel, p) for p in data["interruptions"]],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kernel", required=True, type=Path)
    parser.add_argument("--sender", type=int)
    parser.add_argument("--point")
    parser.add_argument("--sync", choices=["full", "process_wal"], default="full")
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    if args.sender is not None:
        child(args.kernel, args.database, args.sender, args.point, Authority(args.sync))
    else:
        print(json.dumps(experiment(args.kernel), indent=2))
