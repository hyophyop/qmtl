"""Exercise logical and physical cuts with an isolated peer. No external endpoints."""

from dataclasses import replace

import pytest
from qmtl_runtime.dispatch import Journal, command_record, recoverable
from qmtl_runtime.dispatch_gate import Current, Intent, Lane, Refusal
from qmtl_runtime.dispatch_mock import (
    Recorder,
    Skipped,
    Transmission,
    reconcile,
    ticket,
)
from qmtl_runtime.dispatch_pool import End, Link, Pool
from qmtl_runtime.transport import Failure

from scripts.action_cases import episode, verify
from scripts.dispatch_cases import (
    cancel,
    case,
    config,
    fact,
    prepared,
    quote,
    record,
    request,
    revoke,
    send,
    trade,
)

source, target = case("network_paths")
DATA, WANT = source["send"], target["send"]
REQUEST = request(DATA["command"], DATA["reservation_units"])


def intent(event=None, key="open"):
    event = event or send(REQUEST)
    return Intent.request(key, command=event["command"], version=event["version"], cut=event["cut"])


def paths():
    return Pool.open(
        1,
        tuple(Link(name, Lane.NEW, 1, ready == "ready") for name, ready in DATA["preparation"])
        + (Link("D4", Lane.CANCEL, 1),),
    )


def test_four_final_cuts(tmp_path, kernel_path):
    paths_at_commit = []
    for i, probe in enumerate(DATA["final_checks"]):
        now = 120
        with (
            Journal(tmp_path / str(i), kernel_path, config(), create=True) as journal,
            Recorder(paths(), lambda: now) as client,
        ):
            record(journal, prepared(REQUEST))
            before = journal.read()
            slot = client.prepare(intent(), DATA["expires_us"]).slot
            assert before == journal.read()
            now = probe["now_us"]
            if probe["revoked"]:
                journal.apply("withdraw", revoke(REQUEST, 121))
            if not probe["generation_current"]:
                client.reconnect(slot.attempt.connection, 2)
            result = client.send(journal, slot)
            prefix = journal.read()
            paths_at_commit.append(prefix.issued[0].attempt.connection if prefix.issued else None)
            if prefix.issued:
                assert isinstance(result, Transmission) and result.complete
                assert prefix.events[-1]["at"] == now
                assert prefix.issued == (result.issued,)
                received = client.pairs[slot.attempt.connection].peer.recv(128)
                assert received == ticket(command_record(prefix.frames[-1]))
                assert len(received) == DATA["request_bytes"]
                assert client.pool.outstanding == 1
                assert client.finish(slot, End.COMPLETE)
            else:
                assert isinstance(result, Skipped) and not result.duplicate
                assert prefix.frames[-1]["reserved"] == WANT["held_while_unknown"]
                for pair in client.pairs.values():
                    pair.peer.setblocking(False)
                    with pytest.raises(BlockingIOError):
                        pair.peer.recv(1)
            assert client.pool.outstanding == 0
    assert paths_at_commit == WANT["commit_paths"]


def test_slot_release_is_not_reconciliation(tmp_path, kernel_path):
    with (
        Journal(tmp_path / "owner", kernel_path, config(), create=True) as journal,
        Recorder(paths(), lambda: 122) as client,
    ):
        record(journal, prepared(REQUEST))
        slot = client.prepare(intent(), 125).slot
        written = client.send(journal, slot, chunk=9)
        pair = client.pairs["B2"]
        assert pair.peer.recv(100) == ticket(command_record(journal.read().frames[-1]))
        pair.peer.sendall(b"header")
        assert pair.sender.recv(6) == b"header"
        assert client.pool.outstanding == 1
        assert client.send(journal, slot) == Skipped("in_flight", True)
        assert client.pool.outstanding == 1
        returned = [client.finish(slot, End.TIMEOUT)]
        client.reconnect("B2", 2)
        retry = client.prepare(intent(), 125).slot
        assert retry.attempt.connection == DATA["on_restart"]["available_path"]
        returned.append(client.finish(slot, End.COMPLETE))
        assert sum(returned) == WANT["returned_slots"] and client.pool.outstanding == 1
        assert client.send(journal, retry).duplicate
        assert client.pool.outstanding == 0
        prefix = journal.read()
        assert prefix.issued == (written.issued,)
        assert recoverable(prefix.frames[-1])["action"] == "reconcile"
        assert prefix.frames[-1]["reserved"] == 5
        for i, (_, command, fill, size) in enumerate(DATA["late_fills"]):
            assert written.issued.order == command
            row = reconcile(
                journal, written.issued, f"trade{i}", trade(REQUEST, 123 + i, size, fill)
            )
        assert row.frame["used"] == WANT["unique_filled_units"]
        assert row.frame["reserved"] == WANT["remaining_units"]
        assert row.frame["result"] == "unchanged"
        with pytest.raises(Failure, match="request_conflict"):
            reconcile(journal, written.issued, "bad", trade(request("wrong"), 125))
        with pytest.raises(Failure, match="recovery_required"):
            reconcile(journal, replace(written.issued, owner_epoch=2), "bad", trade(REQUEST, 125))


@pytest.mark.parametrize("action", ["after_final", "overlap", "withdrawn"])
def test_original_action_contract_over_physical_paths(tmp_path, kernel_path, action):
    trial = episode(action)
    now = 0
    issued = {}
    with (
        Journal(tmp_path / "trial", kernel_path, trial.config, create=True) as journal,
        Recorder(paths(), lambda: now) as client,
    ):
        for key, event in trial.events:
            now = event["at"]
            if event["type"] == "send":
                order = intent(event, key)
                slot = client.prepare(order, 1000).slot
                receipt = client.send(journal, slot)
                if isinstance(receipt, Transmission):
                    issued[order.command] = receipt.issued
                    peer = client.pairs[slot.attempt.connection].peer
                    assert peer.recv(128) == ticket(command_record(journal.read().frames[-1]))
                    assert client.finish(slot, End.COMPLETE)
                    assert (slot.attempt.pool == "cancel") == (
                        event["command"]["action"] == "cancel"
                    )
                else:
                    assert key == "hedge" and action == "withdrawn"
            elif event["type"] in ("cancel_final", "amend_final", "trade", "accepted"):
                ident = event["order"] if event["type"] in ("trade", "accepted") else event["id"]
                reconcile(journal, issued[ident], key, event)
            else:
                journal.apply(key, event)
        final = journal.read()
        verify(trial, final.frames)
        assert tuple(issued.values()) == final.issued and not client.pool.outstanding


@pytest.mark.parametrize(
    "change,reason",
    [
        (revoke(REQUEST, 100), "revoked"),
        (quote(101, 2), "stale_quote"),
        (fact(101, "transfer", epoch=1), "ownership_lost"),
        (fact(101, "gap", market="X"), "gap"),
    ],
)
def test_account_prefix_is_reread_before_issue(tmp_path, kernel_path, change, reason):
    path = tmp_path / "account"
    with (
        Journal(path, kernel_path, config(), create=True) as owner,
        Recorder(paths(), lambda: 122) as client,
    ):
        record(owner, prepared(REQUEST))
        slot = client.prepare(intent(), 125).slot
        with Journal(path, kernel_path, config()) as other:
            other.apply("changed", change)
        assert client.send(owner, slot) == Skipped(reason)
        assert not owner.read().issued
        assert not client.pool.outstanding


@pytest.mark.parametrize("expiry", ["before", "after", "partial"])
def test_expiry_before_or_after_commit(tmp_path, kernel_path, expiry):
    times = iter(
        {"before": [120, 124], "after": [120, 121, 124], "partial": [120, 121, 122, 124]}[expiry]
    )
    with (
        Journal(tmp_path / "account", kernel_path, config(), create=True) as owner,
        Recorder(paths(), lambda: next(times, 124)) as client,
    ):
        record(owner, prepared(REQUEST))
        slot = client.prepare(intent(send(REQUEST, deadline=123)), 125).slot
        result = client.send(owner, slot, chunk=12)
        prefix = owner.read()
        if expiry == "before":
            assert result == Skipped("deadline_exceeded")
            assert not prefix.issued
        else:
            assert result.error == "deadline_exceeded"
            assert result.written == (0 if expiry == "after" else 12)
            assert prefix.issued == (result.issued,)
        assert prefix.frames[-1]["reserved"] == 5
        assert not client.pool.outstanding


def test_retry_ignores_clock_and_link_only(tmp_path, kernel_path):
    with (
        Journal(tmp_path / "db", kernel_path, config(), create=True) as journal,
        Recorder(paths(), lambda: 122) as client,
    ):
        record(journal, prepared(REQUEST))
        slot = client.prepare(intent(), 125).slot
        first = client.send(journal, slot)
        retry = client.prepare(intent(), 125).slot
        repeated = journal.issue(retry, lambda: pytest.fail("must not read another clock"))
        assert repeated.duplicate and repeated.outbound is None
        assert client.finish(retry, End.UNUSED)
        changed = client.prepare(intent(send({**REQUEST, "price": 9})), 125).slot
        with pytest.raises(Failure, match="request_conflict"):
            client.send(journal, changed)
        assert journal.read().issued == (first.issued,)
        assert client.pool.outstanding == 1
        assert client.finish(slot, End.COMPLETE)


@pytest.mark.parametrize(
    "mutation",
    [
        {"quantity": True},
        {"price": 1.5},
        {"scope": ["W"]},
        {"id": "wrong id"},
        {"quantity": 0},
    ],
)
def test_request_boundary(mutation):
    with pytest.raises(Failure):
        intent(send({**REQUEST, **mutation}))


def test_ready_links_reserve_cancellation_and_stale_release_is_inert():
    shared = Pool.open(5, (Link("A", Lane.SHARED, 1), Link("B", Lane.SHARED, 1)))
    state, first = shared.prepare(intent(), 120, 125)
    assert state.prepare(intent(), 120, 125) == (state, None)
    state, c = state.prepare(intent(cancel(REQUEST, 120, 2), "reduce"), 120, 125)
    assert state.outstanding == 2 and c.slot.attempt.connection == "B"
    assert Current(replace(first.slot), 121).refusal(first.slot) is Refusal.CHANGED
    state = state.finish(first.slot, End.ERROR, 123).reconnect("A", 2)
    state, next_cancel = state.prepare(intent(cancel(REQUEST, 124, 2), "again"), 124, 125)
    assert next_cancel.slot.attempt.generation == 2
    assert state.finish(first.slot, End.COMPLETE, 125) is state
    assert state.outstanding == 2


@pytest.mark.parametrize("point", DATA["lost_after_consumption"])
def test_abrupt_loss_at_physical_write_boundary(tmp_path, kernel_path, point):
    from scripts.send_loss import trial

    result = trial(tmp_path, kernel_path, point)
    assert result["state"] == "reconcile"
    assert result["peer_bytes"] == DATA["lost_after_consumption"][point]
    assert result["ticket_bytes"] == DATA["request_bytes"]
    assert result["after"] == DATA["on_restart"]["available_path"]
    for name, value in DATA["durable_consumption"].items():
        assert result[name] == value
    for name in (
        "consumptions",
        "reissues",
        "held_while_unknown",
        "remaining_units",
        "unique_filled_units",
    ):
        assert result[name] == WANT[name]


def test_disconnect_before_issue_can_fall_back_without_consumption(tmp_path, kernel_path):
    with (
        Journal(tmp_path / "db", kernel_path, config(), create=True) as journal,
        Recorder(paths(), lambda: 122) as client,
    ):
        record(journal, prepared(REQUEST))
        slot = client.prepare(intent(), 125).slot
        client.pairs[slot.attempt.connection].sender.close()
        assert client.send(journal, slot) == Skipped("slot_changed")
        assert not journal.read().issued
        fresh = client.prepare(intent(), 125).slot
        assert fresh.attempt.connection == "C3"
        result = client.send(journal, fresh)
        assert result.complete and journal.read().issued == (result.issued,)
        client.close()
        assert not client.pool.outstanding and not client.pairs
        assert not client.finish(fresh, End.COMPLETE)


def test_identity_or_clock_change_while_waiting_for_the_writer(tmp_path, kernel_path):
    with Journal(tmp_path / "db", kernel_path, config(), create=True) as journal:
        record(journal, prepared(REQUEST))
        now = 120
        with Recorder(paths(), lambda: now) as client:
            slot = client.prepare(intent(), 125).slot

            def after_wait(sql):
                nonlocal now
                if sql.lower() == "begin immediate":
                    now = 126

            journal._db.set_trace_callback(after_wait)
            assert client.send(journal, slot) == Skipped("preparation_expired")
            assert not client.pool.outstanding and not journal.read().issued


@pytest.mark.parametrize("write", [0, 12])
def test_generation_change_after_commit_cannot_move_bytes(tmp_path, kernel_path, write):
    calls = 0
    original = None

    def clock():
        nonlocal calls, original
        calls += 1
        if calls == 3 + int(bool(write)):
            if write:
                original = client.pairs["B2"].peer.recv(80)
            client.reconnect("B2", 2)
        return 122

    with (
        Journal(tmp_path / "db", kernel_path, config(), create=True) as owner,
        Recorder(paths(), clock) as client,
    ):
        record(owner, prepared(REQUEST))
        slot = client.prepare(intent(), 125).slot
        result = client.send(owner, slot, chunk=12)
        assert result.error == "slot_changed" and result.written == write
        prior = owner.read()
        if write:
            assert original == ticket(command_record(prior.frames[-1]))[:write]
        assert prior.issued == (result.issued,)
        assert prior.issued[0].attempt.generation == 1
        assert not client.pool.outstanding
        new = client.prepare(intent(), 125).slot
        assert client.send(owner, new).duplicate
        assert owner.read() == prior and not client.pool.outstanding
        for link in client.pairs.values():
            link.peer.setblocking(False)
            with pytest.raises(BlockingIOError):
                link.peer.recv(1)


def test_failed_record_write_leaves_no_slot_or_issuance(tmp_path, kernel_path):
    with (
        Journal(tmp_path / "db", kernel_path, config(), create=True) as journal,
        Recorder(paths(), lambda: 122) as client,
    ):
        record(journal, prepared(REQUEST))
        prefix = journal.read()
        slot = client.prepare(intent(), 125).slot
        journal._db.execute(
            "create trigger drop_write before insert on entries begin select raise(ignore); end"
        )
        with pytest.raises(Failure, match="recovery_required"):
            client.send(journal, slot)
        assert not client.pool.outstanding and journal.read() == prefix
        assert "B2" not in client.pairs
        journal._db.execute("drop trigger drop_write")
        other = client.prepare(intent(), 125).slot
        assert other.attempt.connection == "C3" and client.send(journal, other).complete
        assert len(journal.read().issued) == 1


def test_original_denial_never_turns_into_an_issuance_on_replay(tmp_path, kernel_path):
    from scripts.dispatch_cases import grant

    now = 120
    with (
        Journal(tmp_path / "db", kernel_path, config(), create=True) as owner,
        Recorder(paths(), lambda: now) as client,
    ):
        record(owner, prepared(REQUEST))
        slot = client.prepare(intent(), 125).slot
        owner.apply("revoke", revoke(REQUEST, 121))
        now = 122
        assert client.send(owner, slot) == Skipped("revoked")
        owner.apply("renew", grant(REQUEST, 123, revision=2))
        now = 124
        other = client.prepare(intent(), 125).slot
        assert client.send(owner, other) == Skipped("revoked", True)
        assert not client.pool.outstanding and not owner.read().issued


@pytest.mark.parametrize(
    "fault", ["steady", "delayed", "failed_read", "switch", "stall", "interrupt"]
)
def test_fresh_peer_repeats_each_failure_class(tmp_path, kernel_path, fault):
    from scripts.send_audit import verify
    from scripts.send_trial import Case, trial

    spec = Case(0, fault, 3, True, "apply2", "apply")
    observed = trial(tmp_path, kernel_path, spec)
    verify(observed, spec)
