"""Use an explicit clock for exact endpoints, and controlled reads for the public API."""

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from qmtl import Failure
from qmtl import world as sdk
from qmtl.waiting import Wait
from qmtl_runtime.transport import encode

SPEC = json.loads(Path("contracts/fixtures/wait_deadline.json").read_bytes())
DATA, EXPECTED = SPEC["input"], SPEC["expected"]
MS = 1_000_000


def status(state):
    return dict(state=state, stage=state, complete=state == "complete")


def assert_timeout(error):
    assert error.code == "timeout"
    assert {"stage": error.stage, "context": error.context} == EXPECTED["timeout"]


@pytest.mark.parametrize("name", DATA["cases"])
def test_clock(name):
    limit, target, now, replies = DATA["cases"][name]
    budget = Wait("q7", "R7", limit / 1000, target, 0)
    starts = []
    try:
        for duration, state in replies:
            budget.remaining(now * MS)
            starts.append(now)
            now += duration
            if state in {"connection_failed", "read_revoked"}:
                budget.remaining(now * MS)
                break
            delay = budget.delay(status(state), now * MS)
            if delay is None:
                break
            now += int(delay * 1000)
        else:
            raise AssertionError("unexpected poll")
    except Failure as error:
        assert_timeout(error)
        state = error.code
    assert [state, starts] == EXPECTED["cases"][name]


def handle(monkeypatch, read, *, workers=None):
    accepted = SimpleNamespace(request_id="q7", run="R7")
    world = SimpleNamespace(
        _session=SimpleNamespace(_call=read, _observations=workers or ThreadPoolExecutor())
    )

    def observe(scope, value, *, expected):
        assert scope is world and expected is accepted
        return sdk.Run(scope, accepted, encode(value), value)

    monkeypatch.setattr(sdk, "_run", observe)
    return observe(world, status(DATA["cached"]), expected=accepted)


@pytest.mark.parametrize("timeout", [True, -1, float("inf"), float("nan"), "1", 2**53 + 1])
def test_invalid_limit_never_reaches_transport(monkeypatch, timeout):
    run = handle(monkeypatch, lambda *a, **kw: pytest.fail("read"))
    with pytest.raises(Failure, match="invalid_input"):
        run.wait(timeout=timeout)


def test_expired_worker_cannot_dispatch(monkeypatch):
    run = handle(monkeypatch, lambda *a, **kw: pytest.fail("read"))
    monkeypatch.setattr(sdk, "time", SimpleNamespace(monotonic_ns=lambda: 20 * MS))
    with pytest.raises(Failure) as error:
        run._sample(Wait("q7", "R7", 0.020, None, 0))
    assert_timeout(error.value)


@pytest.mark.parametrize("asynchronous", [False, True])
def test_expiry_cannot_start_another_lookup_or_reuse_cache(monkeypatch, asynchronous):
    starts = []
    now = 0

    def reach_end(_delay):
        nonlocal now
        now = 10_000 * MS

    async def pause(delay):
        reach_end(delay)

    def read(message, **options):
        assert message == EXPECTED["next"]
        starts.append(now)
        return status("accepted" if len(starts) == 1 else "complete")

    run = handle(monkeypatch, read)
    monkeypatch.setattr(sdk, "time", SimpleNamespace(monotonic_ns=lambda: now, sleep=reach_end))
    monkeypatch.setattr(
        sdk,
        "asyncio",
        SimpleNamespace(timeout=asyncio.timeout, wrap_future=asyncio.wrap_future, sleep=pause),
    )
    # Leave ample real time for thread dispatch. The clock advances by exactly
    # the chosen budget on the first simulated sleep.
    with pytest.raises(Failure) as error:
        if asynchronous:
            asyncio.run(sdk.AsyncRun(run).wait(timeout=10))
        else:
            run.wait(timeout=10)
    assert_timeout(error.value)
    assert starts == [0]
    assert run.status()["complete"] and starts == [0, now]


@pytest.mark.parametrize("asynchronous", [False, True])
def test_blocked_read_may_outlive_the_wait_but_cannot_poll_again(monkeypatch, asynchronous):
    reads = []
    release = threading.Event()
    finished = threading.Event()

    def read(message, *, read_limit=None):
        reads.append(message)
        if len(reads) == 1:
            assert 0 < read_limit <= 0.5
            release.wait(timeout=8)
            finished.set()
        return status("complete")

    run = handle(monkeypatch, read)

    async def check():
        try:
            await sdk.AsyncRun(run).wait(timeout=0.5)
        finally:
            release.set()

    try:
        with pytest.raises(Failure) as error:
            if asynchronous:
                asyncio.run(check())
            else:
                run.wait(timeout=0.5)
        assert_timeout(error.value)
        if not asynchronous:
            assert not finished.is_set()
    finally:
        release.set()
    assert finished.wait(5)
    assert run.wait(timeout=0).summary()["complete"]
    assert reads == [EXPECTED["next"]] * 2


def test_cancelling_a_queued_wait_never_dispatches_it(monkeypatch):
    calls = []
    block = threading.Event()

    async def cancel(handle):
        waiter = asyncio.create_task(sdk.AsyncRun(handle).wait())
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter

    with ThreadPoolExecutor(max_workers=1) as worker:
        occupied = worker.submit(block.wait, 10)
        run = handle(monkeypatch, lambda *a, **kw: calls.append(a), workers=worker)
        try:
            asyncio.run(cancel(run))
        finally:
            block.set()
        assert occupied.result()
    assert not calls


def test_session_close_prevents_future_wait_dispatch(monkeypatch):
    with ThreadPoolExecutor(max_workers=1) as worker:
        run = handle(monkeypatch, lambda *a, **kw: pytest.fail("dispatched"), workers=worker)
    run._world._session._closed = True
    with pytest.raises(Failure, match="session_closed"):
        run.wait()
