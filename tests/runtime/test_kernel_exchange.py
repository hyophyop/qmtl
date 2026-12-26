"""Bounded exchanges, including stale answers after an interrupted read."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import sys

import pytest

from qmtl_runtime import kernel
from qmtl_runtime.dispatch import Journal
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure, encode
from scripts.dispatch_cases import case, config, prepared, record, request, send

DATA, WANT = case("kernel_exchange")
FIRST, SECOND = DATA["calls"]


@pytest.fixture
def responder(tmp_path):
    """One local child. Never depend on a sleep, process startup time or packet size."""
    program = tmp_path / "responder"
    program.write_text(
        f"#!{sys.executable}\n"
        r"""
import json
import os
import signal
import sys

if os.path.exists(sys.argv[0] + ".blocked"):
    signal.pause()
for line in sys.stdin.buffer:
    op = json.loads(line)["op"]
    with open(sys.argv[0] + ".calls", "a") as calls:
        print(op, file=calls)
    if op == "closed":
        break
    if op == "short":
        os.write(1, b'{"ok":true,"value":1}')
        break
    if op == "bad_json":
        print('{"ok":true,"value":}\n', end="", flush=True)
    elif op == "bad_envelope":
        print('{"ok":true,"error":"invalid_input"}', flush=True)
    elif op == "refuse":
        print('{"ok":false,"error":"invalid_input"}', flush=True)
    else:
        print(json.dumps(dict(ok=True, value=op), separators=(",", ":")), flush=True)
"""
    )
    program.chmod(0o700)
    return program


def unavailable(call):
    with pytest.raises(Failure) as error:
        call()
    assert WANT["interrupted"].items() <= error.value.response().items()


def retired(owner):
    assert owner.alive() is WANT["reusable"]
    assert owner._process.stdin.closed and owner._process.stdout.closed
    unavailable(lambda: owner(SECOND))


def test_one_deadline_on_a_monotonic_clock():
    origin = 12345678909876
    assert kernel.BUDGET_NS == DATA["budget_ns"]
    limit = origin + kernel.BUDGET_NS
    assert [kernel.remaining_ns(limit, origin + t) for t in DATA["elapsed_ns"]] == WANT[
        "remaining_ns"
    ]


@pytest.mark.parametrize("fault", DATA["broken"])
def test_an_interrupted_request_cannot_answer_the_next_one(responder, monkeypatch, fault):
    with Kernel(responder) as owner:

        def interrupt(*_):
            raise OSError("private evidence")

        with monkeypatch.context() as patch:
            if fault == "write_error":
                patch.setattr(owner._process.stdin, "write", interrupt)
            elif fault == "read_error":
                patch.setattr(owner._selector, "select", interrupt)
            op = FIRST if fault.endswith("_error") else fault
            unavailable(lambda: owner(op))
        retired(owner)
    with Kernel(responder) as reopened:
        assert [reopened(SECOND)] == WANT["after_restart"]
    calls = responder.with_suffix(".calls").read_text().splitlines()
    assert calls.count(SECOND) == 1 + WANT["extra_writes"]


def test_cancel_after_the_reply_is_ready_retires_the_pipe(responder, monkeypatch):
    with Kernel(responder) as owner:
        wait = owner._selector.select

        def cancel(timeout):
            assert wait(timeout)
            raise KeyboardInterrupt

        monkeypatch.setattr(owner._selector, "select", cancel)
        with pytest.raises(KeyboardInterrupt):
            owner(FIRST)
        retired(owner)
        assert responder.with_suffix(".calls").read_text().splitlines() == [FIRST]


def test_a_complete_refusal_does_not_retire_the_pipe(responder):
    with Kernel(responder) as owner:
        with pytest.raises(Failure) as error:
            owner("refuse")
        assert error.value.stage == "refuse"
        assert [error.value.code, owner(SECOND)] == WANT["after_refusal"]
        assert owner.alive()


@pytest.mark.parametrize("stall", DATA["stalls"])
def test_a_partial_exchange_never_restarts_the_budget(responder, monkeypatch, stall):
    if stall == "request":
        responder.with_suffix(".blocked").touch()
    now = 0
    budget = DATA["budget_ns"]

    def fill(data):
        nonlocal now
        size = write(data)
        assert 0 < size < len(data)
        now = budget
        return size

    def partial(size):
        nonlocal now
        part = read(1)
        if stall == "slow_chunks":
            now += budget // 3
        elif part == b"\n":
            now = budget
        else:
            now = budget - 1
        return part

    with Kernel(responder) as owner:
        with monkeypatch.context() as patch:
            patch.setattr(kernel, "monotonic_ns", lambda: now)
            if stall == "request":
                write = owner._process.stdin.write
                patch.setattr(owner._process.stdin, "write", fill)
                unavailable(lambda: owner(FIRST, padding="x" * (1024 * 1024)))
            else:
                if stall == "silence":
                    patch.setattr(owner._selector, "select", lambda _: [])
                else:
                    read = owner._process.stdout.read
                    patch.setattr(owner._process.stdout, "read", partial)
                unavailable(lambda: owner(FIRST))
        retired(owner)


def test_large_request_and_last_byte_just_inside_the_deadline(responder, monkeypatch):
    now = 0
    body = dict(padding="a" * (1024 * 1024))

    def partial(size):
        nonlocal now
        part = read(1)
        if part == b"\n":
            now = DATA["budget_ns"] - 1
        return part

    with Kernel(responder) as owner:
        with monkeypatch.context() as patch:
            patch.setattr(kernel, "monotonic_ns", lambda: now)
            read = owner._process.stdout.read
            patch.setattr(owner._process.stdout, "read", partial)
            reply = owner.exchange(FIRST, **body)
        assert reply.value == FIRST
        assert reply.request_bytes == len(encode(dict(op=FIRST, **body)))
        assert reply.response_bytes == len(encode(dict(ok=True, value=FIRST))) + 1
        assert owner(SECOND) == SECOND


def test_other_callers_only_read_their_own_answers(responder):
    operations = [f"op{i}" for i in range(24)]
    with Kernel(responder) as owner, ThreadPoolExecutor(4) as pool:
        assert list(pool.map(owner, operations)) == operations


def test_unconfirmed_kernel_step_is_not_dispatched_twice(tmp_path, kernel_path, monkeypatch):
    path = tmp_path / "ledger"
    order = request()
    seen = {}

    def count(owner):
        return owner._db.execute("select count(*) from entries").fetchone()[0]

    with Journal(path, kernel_path, config(), create=True) as owner:
        record(owner, prepared(order))
        seen["before"] = count(owner)
        wait = owner._kernel._selector.select

        def lose_answer(timeout):
            assert wait(timeout)
            raise OSError("after the real kernel computed the next step")

        monkeypatch.setattr(owner._kernel._selector, "select", lose_answer)
        unavailable(lambda: owner.apply("consume", send(order)))
        assert not owner._kernel.alive()
        seen["after_failure"] = count(owner)
    with Journal(path, kernel_path, config()) as owner:
        sent = owner.apply("consume", send(order))
        seen["after_recovery"] = count(owner)
        again = owner.apply("consume", send(order))
        seen["after_repeat"] = count(owner)
        assert sent.frame == again.frame and again.duplicate
        seen["commands"] = sum(result.outbound is not None for result in (sent, again))
    assert seen == WANT["recorded"]


def test_no_further_write_when_writable_notification_is_late(responder, monkeypatch):
    now = 0
    attempts = []

    with Kernel(responder) as owner:
        writable = kernel.DefaultSelector()
        wait = writable.select

        def delayed(timeout):
            nonlocal now
            ready = wait(timeout)
            assert ready
            now = DATA["budget_ns"]
            return ready

        def would_block(data):
            attempts.append(len(data))
            return None

        monkeypatch.setattr(kernel, "monotonic_ns", lambda: now)
        monkeypatch.setattr(kernel, "DefaultSelector", lambda: writable)
        monkeypatch.setattr(writable, "select", delayed)
        monkeypatch.setattr(owner._process.stdin, "write", would_block)
        unavailable(lambda: owner(FIRST))
        assert len(attempts) == 1
        retired(owner)


def test_wire_probe_counts_split_messages_once(responder, monkeypatch):
    from scripts.recording_probe import Counter

    with Kernel(responder) as owner:
        child = owner._process
        write, read = child.stdin.write, child.stdout.read
        monkeypatch.setattr(child.stdin, "write", lambda data: write(data[:3]))
        monkeypatch.setattr(child.stdout, "read", lambda n: read(2))
        child.stdin = sent = Counter(child.stdin)
        child.stdout = received = Counter(child.stdout)
        answer = owner.exchange(FIRST)
        assert answer.value == FIRST
        assert sent.calls == received.calls == 1
        assert sent.size == len(encode({"op": FIRST})) + 1
        assert received.size == len(encode({"ok": True, "value": FIRST})) + 1
