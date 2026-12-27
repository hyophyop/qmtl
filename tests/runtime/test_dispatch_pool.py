"""Selection, recovery, isolation and optional work without an account."""

from dataclasses import replace
from itertools import product

import pytest
from qmtl_runtime.dispatch_gate import Lane
from qmtl_runtime.dispatch_mock import Recorder
from qmtl_runtime.dispatch_pool import End, Link, Pool, Selection
from qmtl_runtime.dispatch_warm import HEALTH, OK, Warmup, Window, candidates
from qmtl_runtime.path_policy import Capacity
from qmtl_runtime.transport import Failure

from scripts.send_selector import CANCEL, NEW


def pool(split=True, mode=Selection.OFF, size=4):
    def lane(i):
        if not split:
            return Lane.SHARED
        return Lane.NEW if i < size // 2 else Lane.CANCEL

    return Pool.open(1, tuple(Link(str(i), lane(i), 1) for i in range(size)), mode, max_age_us=5000)


def window(n):
    return Window(n, Capacity("health", 10, 0, 2), 1000, 1_000_000_000, 10)


@pytest.mark.parametrize(("split", "n", "mode"), tuple(product([False, True], [1, 2, 4], Selection)))
def test_only_preallocated_health_reads_can_run_before_signal(split, n, mode):
    initial = pool(split)
    charge = Warmup(window(n))
    with Recorder(initial, lambda: 1) as client:
        sessions = dict(client.pairs)
        observed = charge.run(client, mode, lambda: False)
        expected = 2 * n if mode is Selection.APPLY else 0
        assert len(observed) == expected
        assert all(entry.ok and entry.started_us == 1 for entry in observed)
        assert sum(entry.request_bytes + entry.response_bytes for entry in observed) == expected * (
            len(HEALTH) + len(OK)
        )
        assert client.pool is initial and client.pairs == sessions
        assert charge.run(client, mode, lambda: False) == ()
        selected = client.prepare(NEW, 100).slot
        assert sessions[selected.attempt.connection] is client.pairs[selected.attempt.connection]
        urgent = client.prepare(CANCEL, 100).slot
        assert urgent.attempt.connection != selected.attempt.connection
        if split:
            assert urgent.attempt.pool == "cancel" and selected.attempt.pool == "new"
        assert not candidates(client.pool, window(n))


@pytest.mark.parametrize(
    "reason", ["late", "needed", "busy", "budget", "broken", "pending", "generation", "failed_read"]
)
def test_terminate_preparation_without_delaying_a_command(reason):
    initial = pool()
    now = 100
    with Recorder(initial, lambda: now) as client:
        allowance = window(4)
        if reason == "late":
            now = 990
        if reason == "busy":
            client.prepare(NEW, 1000)
        if reason == "budget":
            allowance = replace(allowance, reads=Capacity("health", 10, 1, 2))
        if reason == "broken":
            client.disconnect("0")
        if reason == "failed_read":
            client.pairs["0"].peer.close()
        calls = 0

        def ready():
            nonlocal calls
            calls += 1
            if reason == "generation":
                client.reconnect("0", 2)
            return reason == "needed" or (reason == "pending" and calls >= 2)

        reads = Warmup(allowance).run(client, Selection.APPLY, ready)
        assert len(reads) == int(reason in ("pending", "failed_read"))
        if reason == "failed_read":
            assert not reads[0].ok and "0" not in client.pairs
        assert client.prepare(CANCEL, 1001) is not None


@pytest.mark.parametrize("mode", Selection)
def test_rotation_bounds_delay_concentration_and_returns_capacity(mode):
    state = pool(mode=mode)
    records = {"new": [], "cancel": []}
    now = 0
    for i in range(48):
        proposal = (NEW, CANCEL)[i % 2]
        state, choice = state.prepare(proposal, now, now + 5000)
        target = choice.slot.attempt
        if mode is not Selection.APPLY:
            assert choice.baseline == target.connection
        records[target.pool].append(target.connection)
        delay = 100 if target.connection in {"0", "2"} else 5
        state = state.finish(choice.slot, End.COMPLETE, now + delay, started_us=now)
        now += delay + 1
        assert not state.outstanding
    if mode is Selection.OFF:
        assert all(link.sample is None for link in state.links)
    else:
        assert all(link.sample for link in state.links)
    for lane, path in (("new", "0"), ("cancel", "2")):
        assert len(set(records[lane])) == 2
        hits = records[lane].count(path)
        assert 0 < hits < 12 if mode is Selection.APPLY else hits == 12
    state, choice = state.prepare(NEW, now + 10000, now + 12000)
    assert choice.slot.attempt.connection == choice.baseline


@pytest.mark.parametrize("size", range(2, 9))
def test_selection_against_reference_rotation_on_every_available_subset(size):
    for mask in range(1 << size):
        links = tuple(Link(str(i), Lane.SHARED, 1, bool(mask & (1 << i))) for i in range(size))
        ready = [link.name for link in links if link.online]
        for intent in (NEW, CANCEL):
            state = Pool.open(1, links)
            reservations = []
            for i in range(size + 1):
                state, choice = state.prepare(intent, 1, 100)
                if choice is None:
                    break
                reservations.append(choice.slot)
            assert [x.attempt.connection for x in reservations] == (
                ready if intent is CANCEL else ready[:-1]
            )
            for slot in reservations[::-1]:
                state = state.finish(slot, End.UNUSED, 2)
                assert state.finish(slot, End.TIMEOUT, 2) is state
            assert not state.outstanding and state.links == links


@pytest.mark.parametrize(
    "change", ["same_name", "shared_and_dedicated", "stale_generation", "excess", "bad_capacity"]
)
def test_invalid_layout_or_permissions(change):
    with pytest.raises(Failure):
        if change == "same_name":
            Pool.open(1, (Link("A", Lane.NEW, 1), Link("A", Lane.CANCEL, 1)))
        if change == "shared_and_dedicated":
            Pool.open(1, (Link("A", Lane.SHARED, 1), Link("B", Lane.CANCEL, 1)))
        if change == "stale_generation":
            pool().reconnect("0", 1)
        if change == "excess":
            window(3)
        if change == "bad_capacity":
            replace(window(2), reads=Capacity("cancel", 12, 0, 2))


@pytest.mark.parametrize("probe_us,expected_reads", [(0, 1), (3000, 0)])
def test_peer_interrupts_only_an_admitted_health_read(probe_us, expected_reads, monkeypatch):
    from scripts.send_trial import Case, Peer

    # The first clock call opens the pre-signal window. The next call checks the probe.
    monkeypatch.setattr("qmtl_runtime.dispatch_warm.thread_time_ns", lambda: 0)
    times = iter((0, probe_us))
    with Recorder(pool(), lambda: next(times)) as client:
        original = client.pairs["0"]
        peer = Peer(client, Case(0, "failed_read", 3, True, "apply2", "apply"), 0)
        peer.window()
        reads = peer.warm[0]["reads"]
        assert len(reads) == len(peer.recovered) == expected_reads
        if reads:
            assert reads[0]["response_bytes"] == 0 and reads[0]["connection"] == "0"
        active = client.pairs["0"]
        assert (active is original) == (not reads)
        assert active.peer.fileno() >= 0
