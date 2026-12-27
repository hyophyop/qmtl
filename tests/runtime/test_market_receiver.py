"""Deterministic network-edge interleavings. No calls to public services."""

import asyncio
import json
import threading
from dataclasses import replace
from functools import wraps
from pathlib import Path

import pytest
from qmtl import Binance, Failure
from qmtl_runtime.market_plan import HistoryQuery
from qmtl_runtime.market_receiver import Group, Lane, Scope
from qmtl_runtime.market_socket import ATTEMPTS, BUDGET, WINDOW_US, endpoint, reserve
from qmtl_runtime.market_store import DDL, Job, check_job, history_page, replay, writer
from qmtl_runtime.market_stream import Hold, Pick, Reason, Route
from qmtl_runtime.transport import encode

source = json.loads(Path("contracts/fixtures/market_receiver.json").read_text())
spec, want = source["input"], source["expected"]
symbol = "BTCUSDT"
path1, path2 = Route(1, 1), Route(2, 1)


def async_case(test):
    @wraps(test)
    def run(*a, **kw):
        asyncio.run(test(*a, **kw))

    return run


class Clock:
    at = 100

    def __call__(self):
        return self.at


def raw(quote=None, **updates):
    data = {**(quote or spec["quotes"][0]), **updates}
    return encode({"stream": data["s"].lower() + "@bookTicker", "data": data})


def create(db, path, now, *, run="a", names=(symbol,), ttl=50, bps=1, limit=16, replicas=4):
    job = Job(run, run, "test", Binance.book_ticker(names, connections=replicas).latest(ttl, bps))
    db.executescript(DDL)
    check_job(db, job, initial=True)
    return {n: Lane(job, n, replay(db, job, n), lambda: writer(path), now, limit) for n in names}


def group_for(lanes, db, now, version=1):
    item = next(iter(lanes.values()))
    g = Group(Scope.for_job(item.job, version)[0], db, now)
    g.join(item.job.run, lanes)
    return g


@async_case
async def test_disconnect_rejoin_original_timer_and_conflict(tmp_path):
    path = tmp_path / "state.sqlite"
    now = Clock()
    with writer(path) as db:
        lanes = create(db, path, now)
        lane = lanes[symbol]
        g = group_for(lanes, db, now)
        states = []
        counts = []

        def capture():
            counts.append(len(g.active))
            states.append(lane.status(now(), bool(g.active))["observable"])

        capture()
        capture()
        g.opened(path1)
        capture()
        g.opened(path2)
        capture()
        for idx in (0, 1):
            now.at = spec["checked_us"][idx]
            g.frame(path2, raw(spec["quotes"][idx]), received_us=spec["received_us"][idx])
            await lane.flush()
            capture()
        assert lane.cut.history.count == 1
        assert lane.cut.history.latest.decision.expires_us == 150
        g.lost(path1, "disconnected")
        capture()
        g.lost(path2, "disconnected")
        capture()
        await lane.flush()
        new = Route(1, 2)
        g.opened(new)
        capture()
        assert g.frame(new, raw(), received_us=126) == Reason.DUPLICATE
        capture()
        now.at = spec["checked_us"][2]
        g.frame(new, raw(spec["quotes"][2]), received_us=spec["received_us"][2])
        await lane.flush()
        capture()
        assert counts == want["active"][:-2]
        assert states == want["observable"][:-2]
        assert replay(db, lane.job, symbol) == lane.cut
        assert lane.cut.history.latest.decision.outcome == "narrow"
        conflict = g.frame(new, raw(spec["duplicate_conflict"]), received_us=181)
        assert conflict == Hold(Reason.CONFLICT, 46, 46)
        assert not lane.status(now(), True)["observable"]
        await lane.flush()
        assert g.frame(new, raw(u=47), received_us=181) == conflict
        assert lane.cut.history.count == want["after_conflict"]["decision_count"]
        assert lane.cut.history.position == want["after_conflict"]["position"]
        assert lane.cut.history.latest.decision.expires_us == want["after_restart"]["expired_at_us"]


@async_case
async def test_invalid_first_retired_generation_older_conflict_and_session(tmp_path):
    path = tmp_path / "state.sqlite"
    now = Clock()
    with writer(path) as db:
        lanes = create(db, path, now, names=(symbol, "ETHUSDT"))
        g = group_for(lanes, db, now)
        lane = lanes[symbol]
        g.opened(path1)
        g.opened(path2)
        for bad in [
            b'{"s":2,"s":1}',
            raw(A="0"),
            raw(s="X"),
            b"{}",
            raw().replace(b"btcusdt@", b"ethusdt@"),
        ]:
            assert g.frame(path1, bad, received_us=99) is None
        assert g.counters["invalid"] == 5
        assert isinstance(g.frame(path2, raw(), received_us=100), Pick)
        assert g.frame(path1, raw(), received_us=98) == Reason.DUPLICATE
        g.lost(path1, "timeout")
        new = Route(1, 2)
        g.opened(new)
        assert g.frame(path1, raw(u=45), received_us=99) == Reason.RETIRED
        g.lost(path1, "stale_close")
        assert g.active[1] == new
        assert g.frame(new, raw(u=46), received_us=100).quote.update == 46
        await lane.flush()
        later = create(db, path, now, names=(symbol, "ETHUSDT"), run="B")
        g.join("B", later)
        assert g.frame(new, raw(u=45), received_us=100) == Reason.OLD
        assert not later[symbol].queue
        assert g.frame(new, raw(A="3"), received_us=100) == Reason.OLD
        assert lane.sealed and lane.fence.hold.start == 44
        assert isinstance(g.frame(path2, raw(s="ETHUSDT"), received_us=99, session="changed"), Hold)
        assert lanes["ETHUSDT"].sealed
        for item in (*lanes.values(), *later.values()):
            await item.flush()
        assert lane.cut.history.count == 2 and lane.cut.history.position == 46
        assert replay(db, lane.job, symbol) == lane.cut


@async_case
async def test_delayed_consumer_and_hot_symbol_do_not_serialise_their_peers(tmp_path, monkeypatch):
    path = tmp_path / "state.sqlite"
    now = Clock()
    with writer(path) as db:
        names = (symbol, "ETHUSDT")
        a = create(db, path, now, names=names, limit=2)
        b = create(db, path, now, names=names, run="b", bps=2)
        slow = a[symbol]
        g = group_for(a, db, now)
        assert g.scope == Scope.for_job(b[symbol].job, 1)[0]
        assert g.scope != Scope.for_job(b[symbol].job, 2)[0]
        assert g.scope != replace(g.scope, ttl_us=51)
        assert g.scope != replace(g.scope, replicas=2)
        g.join("b", b)
        g.opened(path1)
        entered = threading.Event()
        release = threading.Event()
        normal = slow._commit

        def wait(cut, batch):
            entered.set()
            if not release.wait(10):
                raise AssertionError("peer never caught up")
            return normal(cut, batch)

        monkeypatch.setattr(slow, "_commit", wait)
        g.frame(path1, raw(), received_us=100)
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            for u in range(45, 51):
                g.frame(path1, raw(u=u), received_us=100)
            g.frame(path1, raw(s="ETHUSDT"), received_us=100)
            await asyncio.gather(b[symbol].flush(), a["ETHUSDT"].flush(), b["ETHUSDT"].flush())
            assert b[symbol].cut.history.count == 7
            assert b[symbol].cut.history.latest.decision.outcome == "narrow"
            assert a["ETHUSDT"].cut.history.count == 1
            assert a["ETHUSDT"].cut.history.latest.decision.outcome == "wide"
            assert slow.status(100, True)["hold"]["from"] == 46
            assert slow.skipped == 5 and not slow.status(100, True)["observable"]
        finally:
            release.set()
        await slow.flush()
        assert slow.cut.history.interruption.hold.reason == Reason.OVERFLOW
        assert slow.cut.history.position == 45
        assert slow.cut.history.frontier == 50
        assert slow.cut.history.interruption.skipped == 5
        assert slow.cut.history.interruption.hold.until == 50
        g.frame(path1, raw(u=51), received_us=100)
        await slow.flush()
        await b[symbol].flush()
        assert slow.cut.history.position == 51
        assert slow.status(100, True)["observable"] and not slow.queue
        assert replay(db, slow.job, symbol) == slow.cut
        assert b[symbol].cut.history.count == 8


def test_budget_is_persistent_and_endpoint_is_fixed(tmp_path):
    path = tmp_path / "state.sqlite"
    with writer(path) as db:
        db.execute(BUDGET)
        for i in range(ATTEMPTS):
            assert reserve(db, i) == 0
    with writer(path) as db:
        assert reserve(db, ATTEMPTS) == WINDOW_US - ATTEMPTS
        assert reserve(db, WINDOW_US) == 0
        assert reserve(db, WINDOW_US) == 1
    assert (
        endpoint((symbol, "ETHUSDT"))
        == "wss://data-stream.binance.vision/stream?streams=btcusdt@bookTicker/ethusdt@bookTicker"
    )
    with pytest.raises(Failure):
        endpoint(("BTCUSDT?foo=bar",))


def test_identical_raw_frame_reuses_only_validation(tmp_path, monkeypatch):
    from qmtl_runtime import market_receiver

    calls = []
    parse = market_receiver.parse_frame

    def checked(data, names):
        calls.append(data)
        return parse(data, names)

    monkeypatch.setattr(market_receiver, "parse_frame", checked)
    with writer(tmp_path / "state.sqlite") as db:
        g = Group(Scope((symbol,), 2, 50, 1), db, Clock())
        g.opened(path1)
        g.opened(path2)
        q = raw()
        assert isinstance(g.frame(path1, q, received_us=99), Pick)
        assert g.frame(path2, q, received_us=98) == Reason.DUPLICATE
        assert g.frame(path2, raw(A="0"), received_us=98) is None
        assert g.frame(path2, q, received_us=100, session="other").reason == Reason.SESSION
        assert calls == [q, raw(A="0")]


@async_case
async def test_history_tracks_observed_omissions_and_pins_each_read(tmp_path):
    path = tmp_path / "history.sqlite"
    given, expected = spec["history"], want["history"]
    now = Clock()
    with writer(path) as db:
        lanes = create(db, path, now, limit=1)
        lane = lanes[symbol]
        group = group_for(lanes, db, now)
        group.opened(path1)
        # No await until all copies have entered. Only one fits.
        for update in [given["before"], *given["skipped"]]:
            group.frame(path1, raw(u=update), received_us=now())
        await lane.flush()
        assert lane.cut.history.frontier == max(given["skipped"])
        restored = create(db, path, now)
        lane = restored[symbol]
        group = group_for(restored, db, now)
        group.opened(path2)
        for update in given["skipped"]:
            group.frame(path2, raw(u=update), received_us=now())
        await lane.flush()
        assert lane.cut.history.position == given["before"]
        assert lane.status(now(), True)["skipped"] == len(given["skipped"])
        assert not lane.status(now(), True)["observable"]
        group.frame(path2, raw(u=given["fresh"]), received_us=now())
        await lane.flush()
        assert lane.status(now(), True)["observable"]

        def read(cursor=None, limit=given["limit"]):
            query = HistoryQuery.parse(dict(symbol=symbol, limit=limit, cursor=cursor))
            page = history_page(db, lane.job, query)
            assert query.matches(lane.job.run, page)
            return page

        first = read()
        group.frame(path2, raw(u=given["after_page_one"]), received_us=now())
        await lane.flush()
        pages = [first]
        while pages[-1]["next"]:
            pages.append(read(pages[-1]["next"]))
        assert {p["through"] for p in pages} == {expected["through"]}
        assert len({p["digest"] for p in pages}) == 1
        assert [[r["ordinal"] for r in p["rows"]] for p in pages] == expected["pages"]
        rows = [r for p in pages for r in p["rows"]]
        assert [r["kind"] for r in rows] == expected["kinds"]
        hold = rows[2]["value"]
        assert {k: hold[k] for k in expected["hold"]} == expected["hold"]
        assert [r["value"]["update"] for r in rows if r["kind"] == "apply"] == expected["applied"]
        assert rows[-1]["value"]["update"] == expected["representative"]
        assert [
            r["value"]["update"] for r in read(limit=256)["rows"] if r["kind"] == "apply"
        ] == expected["next_read"]

        for key, bad in (
            ("run", "unrelated"),
            ("symbol", "ETHUSDT"),
            ("previous", "0" * 64),
            ("digest", "0" * 64),
        ):
            with pytest.raises(Failure, match="invalid_checkpoint"):
                read({**first["next"], key: bad})
        for bad in (True, 0, 257, 3.0):
            with pytest.raises(Failure, match="invalid_input"):
                read(limit=bad)
        with db:
            db.execute("delete from market_log where ordinal=3")
        with pytest.raises(Failure, match="recovery_required") as exc:
            read(first["next"])
        assert exc.value.context == {"from": 3, "through": 4}
