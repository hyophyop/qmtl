"""Ready work shares a commit, never a cursor, a pending selection or a failed CAS."""

import json

from qmtl_runtime import market_store
from qmtl_runtime.market_history import Interruption, observe
from qmtl_runtime.market_plan import Binance
from qmtl_runtime.market_store import (
    DDL,
    Job,
    check_job,
    commit_pending,
    record,
    replay,
    stage,
    writer,
)
from qmtl_runtime.market_stream import SESSION, Hold, Pick, Quote, Reason, Route
from qmtl_runtime.transport import Failure

from scripts.network_options import OPTIONS, direct_row, effects
from scripts.network_probe import ADOPTION, plan
from scripts.network_ready import Ticket, persist

name = "BTCUSDT"


def copy(index):
    q = Quote.parse(dict(s=name, u=index, b="1.100", B="2", a="2", A="4"))
    return Pick(q, Route(1, 2), SESSION, index, 100, 104)


def job(db, run):
    task = Job(run, run, "test", Binance.book_ticker(name).latest(50, 1))
    check_job(db, task, initial=True)
    return task


def test_schedule_and_no_optional_queues_when_off():
    protocol = json.loads(ADOPTION.read_bytes())
    assert [o.name for o in OPTIONS] == protocol["options"]
    schedule = list(plan(True))
    assert len(schedule) == 150
    assert len({(i, load, arm, method) for i, load, arm, method in schedule}) == len(schedule)
    original = (market_store.commit, market_store._row)
    with effects(OPTIONS[0]) as (control, queue):
        assert control.__name__ == "recording" and queue is None
        assert original == (market_store.commit, market_store._row)


def test_one_stale_consumer_does_not_drop_valid_work(tmp_path):
    path = tmp_path / "state.sqlite"
    with writer(path) as db:
        db.executescript(DDL)
        a, b = job(db, "A"), job(db, "B")
        old = replay(db, a, name)
        valid = stage(b, name, replay(db, b, name), (copy(41),))
        stale = stage(a, name, old, (copy(41),))
        actual = record(db, a, name, old, (copy(42),))
        tickets = [Ticket(stale), Ticket(valid)]
        with db:
            persist(db, tickets)
        assert isinstance(tickets[0].failure, Failure) and tickets[1].failure is None
    with writer(path) as db:
        assert replay(db, a, name) == actual
        assert replay(db, b, name) == valid.after
        for task, selection in ((a, actual), (b, valid.after)):
            final = commit_pending(db, task, name, selection, lambda: 125)
            assert final.history.count == 1
    with writer(path) as db:
        assert replay(db, a, name).history.position == 42
        assert replay(db, b, name).history.position == 41


def test_failed_insert_rolls_back_just_that_tail(tmp_path):
    with writer(tmp_path / "state.sqlite") as db:
        db.executescript(DDL)
        a, b = job(db, "A"), job(db, "B")
        db.execute(
            "create trigger fail before insert on market_log when new.run='B' "
            "begin select raise(abort,'simulated error'); end"
        )
        ready = [Ticket(stage(j, name, replay(db, j, name), (copy(41),))) for j in (a, b)]
        with db:
            persist(db, ready)
        assert not ready[0].failure and ready[1].failure
        assert replay(db, b, name).entries == 0
        assert replay(db, a, name) == ready[0].change.after


def test_positional_encoding_replays_exactly(tmp_path):
    path = tmp_path / "state.sqlite"
    with writer(path) as db:
        db.executescript(DDL)
        a = job(db, "A")
        pick = copy(41)
        decision = observe(a.plan, pick, 1, lambda: 150)
        marker = Interruption(Hold(Reason.RESTART, 42), 155)
        for e in (pick, decision, marker):
            assert direct_row(e) == market_store._row(e)
        with effects(OPTIONS[1]):
            first = record(db, a, name, replay(db, a, name), (pick,))
    with writer(path) as db:
        assert replay(db, a, name) == first
        with effects(OPTIONS[1]):
            final = record(db, a, name, first, (decision, marker))
    with writer(path) as db:
        assert replay(db, a, name) == final
        assert final.history.latest.decision.outcome == "expired"
