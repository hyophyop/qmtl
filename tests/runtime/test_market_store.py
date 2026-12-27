"""Durable cuts at selection and at application. No socket or exchange required."""

import json
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest
from qmtl import Binance, Failure
from qmtl_runtime.market_history import Decision, Interruption
from qmtl_runtime.market_store import (
    DDL,
    Job,
    Phase,
    change,
    check_job,
    commit_pending,
    record,
    replay,
    selected,
    verify,
    writer,
)
from qmtl_runtime.market_stream import Hold, Pick, Quote, Reason, Route

fixture = json.loads(Path("contracts/fixtures/market_data.json").read_text())
spec = fixture["input"]["race"]
want = fixture["expected"]["race"]
restart = spec["variants"]["restart"]
after = want["variants"]["restart"]
name = "BTCUSDT"
job = Job(
    "run", "reader", "artifact", Binance.book_ticker(name, connections=4).latest(spec["ttl_us"], 1)
)


def message(i):
    path, gen, u, bid, ask, r, c = spec["copies_in_owner_order"][i - 1]
    q = Quote.parse(dict(s=name, u=u, b=str(bid), a=str(ask), B="1", A="1"))
    return Pick(q, Route(path, gen), spec["session"], i, r, c)


@contextmanager
def prepared(path):
    with writer(path) as db:
        db.execute("pragma journal_mode=wal")
        db.executescript(DDL)
        assert check_job(db, job, initial=True) == Phase.PLANNED
        change(db, job, Phase.PLANNED, Phase.STARTED)
        assert check_job(db, job, initial=False) == Phase.STARTED
        yield db, replay(db, job, name)


def picked(db, first):
    return record(db, job, name, first, tuple(message(i) for i in want["selected_rows"]))


@pytest.mark.parametrize("index", [0, 1])
def test_revive_only_uncommitted_without_reracing(tmp_path, index):
    path = tmp_path / "state.sqlite"
    with prepared(path) as (db, first):
        selected_cut = picked(db, first)
        assert selected_cut.history.frontier == restart["selected_through"]
        committed = restart["committed_through"][index]
        actions = tuple(
            Decision(q, i, t, t, t, 150, "wide")
            for i, (q, t) in enumerate(zip(want["applied"], spec["apply_us"], strict=True), 1)
            if q <= committed
        )
        cut = record(db, job, name, selected_cut, actions)
        assert cut.history.position == committed
    with writer(path) as db:
        recovered = replay(db, job, name)
        assert recovered == cut
        assert [pick.quote.update for pick in recovered.history.pending] == after[
            "apply_after_resume"
        ][index]
        resumed = commit_pending(db, job, name, recovered, lambda: restart["resume_us"])
        assert resumed.history.latest.decision.expires_us == after["expires_us"][index]
        assert resumed.history.latest.pick == message(3)
        assert resumed.history.count == 2
        assert resumed.history.status(active=True, at_us=150)["state"] == "expired"
    with writer(path) as db:
        again = replay(db, job, name)
        assert commit_pending(db, job, name, again, lambda: 400) == resumed
        assert selected(db, job, name, 41) == message(1).quote
        assert selected(db, job, name, 40) is None


def test_selection_only_until_after_original_timer(tmp_path):
    with prepared(tmp_path / "state.sqlite") as (db, first):
        last = commit_pending(db, job, name, picked(db, first), lambda: 150)
        assert last.history.latest.decision.outcome == "expired"
        assert not last.history.status(active=True, at_us=151)["observable"]
        assert last == replay(db, job, name)


@pytest.mark.parametrize(
    "tamper",
    [
        "delete from market_log where ordinal=1",
        "delete from market_log where ordinal=3",
        "delete from market_log where ordinal=4",
        "delete from market_log",
        "update market_log set source_id=100 where ordinal=1",
        "update market_log set digest='wrong' where ordinal=4",
        "update market_log set body='bad' where ordinal=2",
        "update market_tails set entries=entries+1",
        "update market_tails set digest='wrong'",
    ],
)
def test_replay_requires_both_content_and_proven_cut(tmp_path, tamper):
    path = tmp_path / "state.sqlite"
    with prepared(path) as (db, first):
        last = commit_pending(db, job, name, picked(db, first), lambda: 110)
        verify(db, job, name, last)
        with db:
            db.execute(tamper)
    with writer(path) as db, pytest.raises(Failure, match="recovery_required") as err:
        replay(db, job, name)
    assert err.value.context["from"] >= 1


def test_binding_fences_ownership_order_and_closed_runs(tmp_path):
    with prepared(tmp_path / "state.sqlite") as (db, first):
        for new in (
            replace(job, subject="B"),
            replace(job, artifact="other"),
            replace(job, plan=Binance.book_ticker(name).latest(50, 1)),
        ):
            with pytest.raises(Failure, match="recovery_required"):
                check_job(db, new, initial=True)
        cut = picked(db, first)
        with pytest.raises(Failure, match="recovery_required"):
            picked(db, first)
        assert cut == replay(db, job, name)
        with pytest.raises(Failure, match="recovery_required"):
            record(db, job, name, cut, (Decision(42, 1, 115, 116, 117, 150, "wide"),))
        with pytest.raises(Failure, match="recovery_required"):
            record(db, job, name, cut, (Decision(41, 1, 115, 116, 117, 160, "wide"),))
        complete = commit_pending(db, job, name, cut, lambda: 140)
        conflict = replace(
            message(1), quote=replace(message(1).quote, bid_size=message(1).quote.bid)
        )
        stop = Interruption(Hold(Reason.CONFLICT, 41, 41), 141, conflict)
        closed = record(db, job, name, complete, (stop,))
        assert replay(db, job, name) == closed
        assert not closed.history.status(at_us=142, active=True)["observable"]
        assert closed.history.latest == complete.history.latest
        with pytest.raises(Failure, match="recovery_required"):
            record(db, job, name, closed, (message(3),))
        change(db, job, Phase.STARTED, Phase.COMPLETE)
        assert check_job(db, job, initial=True) == Phase.COMPLETE
        with pytest.raises(Failure, match="recovery_required"):
            change(db, job, Phase.COMPLETE, Phase.STARTED)


def test_positional_storage_preserves_named_early_recordings(tmp_path):
    from qmtl_runtime.market_store import _event, _row
    from qmtl_runtime.transport import encode

    for value in (message(1), Decision(41, 1, 120, 121, 122, 150, "wide")):
        _, kind, compact = _row(value)
        named = encode(value.wire())
        assert len(compact) < len(named)
        assert _event(kind, named) == _event(kind, compact) == value
        with pytest.raises(ValueError):
            _event(kind, encode(json.loads(compact)[:-1]))


@pytest.mark.parametrize("reason", [Reason.LOST, Reason.RESTART, Reason.POLICY])
def test_second_hold_cannot_forget_an_unrecovered_omission(tmp_path, reason):
    evidence = json.loads(Path("contracts/fixtures/market_receiver.json").read_bytes())
    given = evidence["input"]["history"]
    expected = evidence["expected"]["history"]
    before, after = given["before"], expected["representative"]

    def quote(u):
        base = message(1)
        return replace(base, quote=replace(base.quote, update=u))

    path = tmp_path / "held.sqlite"
    with prepared(path) as (db, first):
        start = record(db, job, name, first, (quote(before),))
        cut = commit_pending(db, job, name, start, lambda: 120)
        skipped = expected["hold"]
        last = skipped["through"]
        holds = (
            Interruption(
                Hold(Reason.OVERFLOW, skipped["from"], last), 121, skipped=skipped["skipped"]
            ),
            Interruption(Hold(reason, last + 1), 122),
        )
        record(db, job, name, cut, holds)
    with writer(path) as db:
        saved = replay(db, job, name)
        assert saved.history.frontier == last
        assert saved.history.position == before
        assert saved.history.status(at_us=123, active=True)["state"] == reason.value
        for old in given["skipped"]:
            with pytest.raises(Failure, match="recovery_required"):
                record(db, job, name, saved, (quote(old),))
        selected = record(db, job, name, saved, (quote(after),))
        end = commit_pending(db, job, name, selected, lambda: 125)
        assert end == replay(db, job, name)
        assert end.history.position == end.history.frontier == after
        assert end.history.skipped == skipped["skipped"]
        assert end.history.interruption is None
