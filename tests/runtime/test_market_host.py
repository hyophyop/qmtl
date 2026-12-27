"""Run actual DAG receiver lifecycle with controlled public stream boundaries."""

import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from pathlib import Path

import pytest
from qmtl import Binance, Failure
from qmtl_runtime import market_live, market_receiver, market_socket
from qmtl_runtime.market_live import Network
from qmtl_runtime.market_socket import clock
from qmtl_runtime.market_store import DDL, Job, writer
from qmtl_runtime.markets import Markets
from qmtl_runtime.transport import encode

case = json.loads(Path("contracts/fixtures/market_data.json").read_text())
name = "BTCUSDT"


class Public:
    def __init__(self):
        self.opened = 0
        self.closed = 0
        self.feeds = []
        self.owners = []
        self.versions = {}
        self.fail = False

    def grant(self, subject, world, op):
        assert world == "research" and op in ("lookup", "receive")
        if self.fail:
            raise Failure("connection_failed", stage="policy")
        version = self.versions.get(subject, 1)
        return {"read": bool(version % 2), "version": version}

    @asynccontextmanager
    async def stream(self, names):
        q = asyncio.Queue()
        self.opened += 1
        self.feeds.append((names, q))
        self.owners.append(asyncio.current_task())

        async def frames():
            while True:
                frame = await q.get()
                if not frame:
                    return
                yield frame
                q.task_done()

        try:
            yield frames()
        finally:
            self.closed += 1

    async def ready(self, count):
        async with asyncio.timeout(5):
            while self.opened < count:
                await asyncio.sleep(0.001)

    async def send(self, service, u, idx=0, *, symbol=name):
        names, q = self.feeds[idx]
        assert symbol in names
        q.put_nowait(
            encode(
                dict(
                    stream=symbol.lower() + "@bookTicker",
                    data=dict(s=symbol, u=u, b="100", a="100.01", B="1", A="1"),
                )
            )
        )
        await asyncio.wait_for(q.join(), 3)
        await asyncio.gather(
            *(
                g.readers[r][n].flush()
                for g in service.network.groups.values()
                for r in g.readers
                for n in g.scope.names
            )
        )


def setup(path, db, source):
    db.execute("pragma journal_mode=wal")
    return Markets(db, "artifact", source.grant, network=Network(path, clock(), source.stream))


def call(
    service, run, op, *, bps=1, ttl=10000000, connections=4, names=(name,), shards=None, **overrides
):
    plan = Binance.book_ticker(names, connections=connections, shards=shards).latest(ttl, bps)
    request = dict(
        op="market",
        subject=run,
        world="research",
        run=run,
        operation=op,
        artifact="artifact",
        plan=plan.plan(),
        initial=op == "submit",
    )
    return service.handle({**request, **overrides})


def test_shared_transport_independent_authorities_and_terminal_unsubscribe(tmp_path, monkeypatch):
    path = tmp_path / "state.sqlite"
    channels = Public()
    want = case["expected"]["sharing"]
    first, second = case["input"]["sharing"]["consumers"]
    counts = []
    monkeypatch.setattr(market_live, "MAX_CONNECTIONS", 4)
    with writer(path) as db, closing(setup(path, db, channels)) as service:
        assert call(service, first, "submit")["active"] == 0
        assert not channels.feeds and service.host is None
        call(service, first, "resume")
        service.host.call(channels.ready(4))
        counts.append(call(service, first, "lookup")["active"])
        call(service, second, "submit", bps=2)
        counts.append(call(service, second, "resume", bps=2)["active"])
        service.host.call(channels.send(service, 41))
        assert call(service, first, "lookup")["symbols"][name]["state"] == "wide"
        assert call(service, second, "lookup", bps=2)["symbols"][name]["state"] == "narrow"
        assert channels.opened == 4
        call(service, "C", "submit", ttl=100)
        with pytest.raises(Failure, match="capacity_exceeded"):
            call(service, "C", "resume", ttl=100)
        assert call(service, "C", "lookup", ttl=100)["state"] == "planned"
        channels.versions[first] = 2
        service.tick()
        assert list(service.attached) == want["readers_after_revocation"]
        assert channels.closed == 0
        with pytest.raises(Failure, match="read_revoked"):
            call(service, first, "trace")
        service.host.call(channels.send(service, 42))
        trace = call(service, second, "trace", bps=2)
        counts.append(trace["active"])
        assert trace["symbols"][name]["decision_count"] == 2
        assert trace["trace"]["symbols"][name]["latest"]["update"] == 42
        channels.versions[first] = 3
        original = call(service, first, "lookup")
        assert original["symbols"][name]["position"] == 41
        assert original["active"] == 0 and original["state"] == "resume_required"
        with pytest.raises(Failure, match="capacity_exceeded"):
            call(service, first, "resume")
        counts.append(call(service, second, "unsubscribe", bps=2)["active"])
        assert channels.closed == 4
        assert counts == want["active_connections"]
        assert call(service, second, "resume", bps=2)["complete"]
        assert channels.opened == 4


def test_restart_cannot_reactivate_old_quote_or_closed_request(tmp_path, monkeypatch):
    path = tmp_path / "state.sqlite"
    stream = Public()
    with writer(path) as db, closing(setup(path, db, stream)) as service:
        call(service, "A", "submit")
        call(service, "A", "resume")
        service.host.call(stream.ready(4))
        service.host.call(stream.send(service, 44))
        assert call(service, "A", "lookup")["symbols"][name]["observable"]
    assert stream.closed == 4
    with writer(path) as db, closing(setup(path, db, stream)) as service:
        stored = call(service, "A", "trace")
        assert stored["state"] == "resume_required" and not stored["symbols"][name]["observable"]
        assert stream.opened == 4
        call(service, "A", "resume")
        service.host.call(stream.ready(8))
        service.host.call(stream.send(service, 44, idx=4))
        assert not call(service, "A", "lookup")["symbols"][name]["observable"]
        third = next(iter(service.network.links.values()))[2]
        service.host.call(stream.send(service, 46, idx=stream.owners.index(third)))
        current = call(service, "A", "trace")
        assert current["symbols"][name]["observable"]
        assert current["symbols"][name]["decision_count"] == 2
        assert current["trace"]["symbols"][name]["latest"]["connection"] == 3
        query = dict(symbol=name, limit=1, cursor=None)
        page = call(service, "A", "trace", page=query)["trace"]["page"]
        assert page["rows"][0]["kind"] == "pick"
        cursor = page["next"]
        with pytest.raises(Failure, match="invalid_checkpoint"):
            call(service, "A", "trace", page={**query, "cursor": {**cursor, "previous": "0" * 64}})
        assert call(service, "A", "lookup")["active"] == 4
        assert call(service, "A", "unsubscribe")["complete"]
    with writer(path) as db, closing(setup(path, db, stream)) as service:
        for op in ("submit", "resume", "unsubscribe", "trace"):
            assert call(service, "A", op)["complete"]
        assert stream.closed == stream.opened == 8

        def no_unbounded_read(*_):
            pytest.fail("A bounded history read must not replay the entire run")

        monkeypatch.setattr(service, "_recover", no_unbounded_read)
        rest = call(service, "A", "trace", page={**query, "cursor": cursor, "limit": 64})["trace"][
            "page"
        ]
        assert rest["next"] is None and rest["digest"] == page["digest"]
        assert [r["kind"] for r in rest["rows"]] == ["apply", "hold", "pick", "apply"]
        assert rest["rows"][1]["value"]["reason"] == "restart"
        with pytest.raises(Failure, match="recovery_required"):
            call(service, "missing", "resume")


def test_shards_and_permission_outage_do_not_grant_access(tmp_path):
    path = tmp_path / "state.sqlite"
    stream = Public()
    names = case["input"]["plans"]["symbols"]
    params = dict(names=names, shards=3)
    with writer(path) as db, closing(setup(path, db, stream)) as service:
        assert call(service, "A", "submit", **params)["requested"] == 12
        call(service, "A", "resume", **params)
        service.host.call(stream.ready(12))
        groups = call(service, "A", "lookup", **params)["groups"]
        assert [g["active"] for g in groups] == [4, 4, 4]
        for symbol in names:
            assert sum(symbol in names for names, _ in stream.feeds) == 4
        stream.fail = True
        service.tick()
        assert not service.attached
        assert stream.closed == stream.opened == 12
        with pytest.raises(Failure, match="connection_failed"):
            call(service, "A", "trace", **params)
        stream.fail = False
        stream.versions["A"] = 3
        assert call(service, "A", "trace", **params)["active"] == 0


def test_fence_before_waiting_for_socket_close(tmp_path):
    path = tmp_path / "state.sqlite"
    public = Public()
    closing_started = asyncio.Event()
    allow_close = asyncio.Event()

    @asynccontextmanager
    async def blocked(names):
        async with public.stream(names) as frames:
            try:
                yield frames
            finally:
                closing_started.set()
                await allow_close.wait()

    async def disconnect():
        await public.feeds[0][1].put(None)
        await asyncio.wait_for(closing_started.wait(), timeout=3)

    async def release():
        allow_close.set()

    with writer(path) as db, closing(setup(path, db, public)) as service:
        service.network.open_stream = blocked
        call(service, "A", "submit", connections=1)
        call(service, "A", "resume", connections=1)
        service.host.call(public.ready(1))
        service.host.call(public.send(service, 44))
        try:
            service.host.call(disconnect())
            snapshot = call(service, "A", "lookup", connections=1)
            assert public.closed == 0
            assert snapshot["active"] == 0
            assert not snapshot["symbols"][name]["observable"]
            assert snapshot["symbols"][name]["hold"]["reason"] == "disconnected"
        finally:
            service.host.call(release())


def test_largest_admitted_market_plan_keeps_trace_and_page_within_transport(tmp_path):
    path = tmp_path / "state.sqlite"
    stream = Public()
    names = [f"ASSET{i:027d}" for i in range(2048)]
    config = dict(names=names, connections=1)
    with writer(path) as db, closing(setup(path, db, stream)) as service:
        planned = call(service, "A", "submit", **config)
        assert planned["requested"] == 32
        summary = call(service, "A", "trace", **config)
        assert all(set(v) == {"entries", "digest"} for v in summary["trace"]["symbols"].values())
        page = call(
            service, "A", "trace", page=dict(symbol=names[-1], limit=256, cursor=None), **config
        )
        assert len(encode(summary)) and len(encode(page))
        assert page["trace"]["page"]["through"] == 0
        with pytest.raises(Failure, match="capacity_exceeded"):
            call(service, "B", "submit", names=names + ["ONE"], connections=1)
        assert stream.opened == 0


def test_stop_after_selection_cut_finishes_once_without_reopening(tmp_path, monkeypatch):
    path = tmp_path / "selection.sqlite"
    stream = Public()
    with writer(path) as db, closing(setup(path, db, stream)) as service:
        call(service, "A", "submit")
        call(service, "A", "resume")
        service.host.call(stream.ready(4))
        service.host.call(stream.send(service, 41))

        def fail_after_pick(*_):
            raise sqlite3.OperationalError("lost writer between pick and apply")

        with monkeypatch.context() as m:
            m.setattr(market_receiver, "commit_pending", fail_after_pick)
            service.host.call(stream.send(service, 42))
        assert call(service, "A", "lookup")["state"] == "recovery_required"

    with writer(path) as db, closing(setup(path, db, stream)) as service:
        assert call(service, "A", "lookup")["symbols"][name]["pending"] == 1
        stream.versions["A"] = 2
        with pytest.raises(Failure, match="read_revoked"):
            call(service, "A", "unsubscribe")
        stream.versions["A"] = 3
        service.artifact = "replacement"
        with pytest.raises(Failure, match="configuration_mismatch"):
            call(service, "A", "unsubscribe")
        service.artifact = "artifact"
        assert call(service, "A", "lookup")["state"] == "resume_required"
        for op in ("unsubscribe", "unsubscribe", "resume", "trace"):
            result = call(service, "A", op)
            status = result["symbols"][name]
            assert result["complete"] and not status["observable"]
            assert (status["pending"], status["position"], status["decision_count"]) == (0, 42, 2)
        query = dict(symbol=name, limit=64, cursor=None)
        rows = call(service, "A", "trace", page=query)["trace"]["page"]["rows"]
        assert [r["kind"] for r in rows] == ["pick", "apply", "pick", "apply"]
        assert rows[-1]["value"]["expires_us"] == rows[2]["value"]["received_us"] + 10_000_000
        assert stream.opened == stream.closed == 4 and service.host is None


def test_damaged_run_cannot_be_marked_complete_after_stop(tmp_path):
    path = tmp_path / "damage.sqlite"
    stream = Public()
    with writer(path) as db, closing(setup(path, db, stream)) as service:
        call(service, "A", "submit")
        call(service, "A", "resume")
        service.host.call(stream.ready(4))
        service.host.call(stream.send(service, 41))
        with db:
            db.execute("delete from market_log where ordinal=1")
        with pytest.raises(Failure, match="recovery_required"):
            call(service, "A", "unsubscribe")
        assert stream.opened == stream.closed == 4
        assert db.execute("select phase from market_jobs").fetchone()[0] == "started"


@pytest.mark.parametrize("attempt", ["unsubscribe", "resume"])
def test_first_write_error_is_visible_when_changing_a_live_subscription(
    tmp_path, monkeypatch, attempt
):
    path = tmp_path / "unwritten.sqlite"
    stream = Public()
    original = market_receiver.record

    def fail_first(transaction, job, *args):
        if job.run == "A":
            raise sqlite3.OperationalError("no durable observation")
        return original(transaction, job, *args)

    with writer(path) as db, closing(setup(path, db, stream)) as service:
        for run in ("A", "B"):
            call(service, run, "submit")
            call(service, run, "resume")
        service.host.call(stream.ready(4))
        with monkeypatch.context() as m:
            m.setattr(market_receiver, "record", fail_first)
            service.host.call(stream.send(service, 41))
        assert call(service, "A", "lookup")["state"] == "recovery_required"
        with pytest.raises(Failure, match="recovery_required") as error:
            call(service, "A", attempt)
        assert error.value.context == {"symbol": name, "from": 1, "through": None}
        assert call(service, "A", "lookup")["state"] == "resume_required"
        assert call(service, "B", "lookup")["symbols"][name]["position"] == 41
        assert list(service.attached) == ["B"]
        # Only a later explicit request may attach to the surviving group.
        assert not call(service, "A", "resume")["symbols"][name]["observable"]
        service.host.call(stream.send(service, 42))
        for run, count in (("A", 1), ("B", 2)):
            status = call(service, run, "lookup")["symbols"][name]
            assert (status["position"], status["decision_count"]) == (42, count)
        assert stream.opened == 4


@pytest.mark.parametrize("after", [600, 250])
def test_generation_survives_restart_and_wall_clock_rollback(tmp_path, after):
    path = tmp_path / "state.sqlite"
    source = Public()
    generations = []
    for stamp in (600, after):
        with writer(path) as db, closing(setup(path, db, source)) as service:
            service.network.now = lambda: stamp
            if not generations:
                call(service, "A", "submit", connections=1)
            call(service, "A", "resume", connections=1)
            service.host.call(source.ready(len(generations) + 1))
            path_info = call(service, "A", "trace", connections=1)["groups"][0]["paths"][0]
            generations.append(path_info["generation"])
            assert db.execute("select count(*) from market_attempts").fetchone()[0] == len(
                generations
            )
    assert generations[1] > generations[0]


def test_no_slot_reuse_while_cancelled_socket_is_still_closing(tmp_path, monkeypatch):
    monkeypatch.setattr(market_live, "MAX_CONNECTIONS", 1)
    path = tmp_path / "state.sqlite"
    source = Public()
    closing_started = asyncio.Event()
    release = asyncio.Event()

    @asynccontextmanager
    async def slow_close(names):
        async with source.stream(names) as frames:
            try:
                yield frames
            finally:
                closing_started.set()
                await release.wait()

    async def race(network):
        await source.ready(1)
        other = Job("B", "B", "artifact", Binance.book_ticker(name).latest(10000000, 1))
        closing_task = asyncio.create_task(network.remove("A", None))
        try:
            await asyncio.wait_for(closing_started.wait(), timeout=3)
            with pytest.raises(Failure, match="capacity_exceeded"):
                await network.check(other, 1)
        finally:
            release.set()
            await closing_task
        await network.check(other, 1)

    with writer(path) as db, closing(setup(path, db, source)) as service:
        service.network.open_stream = slow_close
        call(service, "A", "submit", connections=1)
        call(service, "A", "resume", connections=1)
        service.host.call(race(service.network))
        assert source.closed == 1


def test_old_log_seeds_sequence_after_attempt_window_expired(tmp_path):
    path = tmp_path / "state.sqlite"
    source = Public()
    with writer(path) as db, closing(setup(path, db, source)) as service:
        call(service, "A", "submit", connections=1)
        call(service, "A", "resume", connections=1)
        service.host.call(source.ready(1))
        service.host.call(source.send(service, 41))
        old = call(service, "A", "trace", connections=1)["groups"][0]["paths"][0]["generation"]
    with writer(path) as db:
        db.execute("drop table market_path_sequence")
        db.execute("delete from market_attempts")
        db.executescript(DDL)
        assert market_socket.allocate(db, 1, 1).generation == old + 1


def test_attempt_and_generation_are_atomic_across_writers(tmp_path):
    path = tmp_path / "state.sqlite"
    with writer(path) as db:
        db.executescript(DDL)
        db.execute(market_socket.BUDGET)
        db.execute(
            "create trigger no_path before insert on market_path_sequence begin select raise(ignore); end"
        )
        with pytest.raises(Failure, match="recovery_required"):
            market_socket.allocate(db, 1, 1)
        assert not db.execute("select * from market_attempts").fetchall()
        db.execute("drop trigger no_path")

    def reserve_one(index):
        with writer(path) as db:
            return market_socket.allocate(db, 1, index)

    with ThreadPoolExecutor(max_workers=4) as pool:
        granted = list(pool.map(reserve_one, range(1, 9)))
    assert sorted(p.generation for p in granted) == list(range(1, 9))
    with writer(path) as db:
        assert db.execute("select count(*) from market_attempts").fetchone() == (8,)
        db.executemany("insert into market_attempts values(1)", [()] * (market_socket.ATTEMPTS - 8))
        db.commit()
        blocked = market_socket.allocate(db, 0, 1)
        assert blocked == market_socket.Cooldown(market_socket.WINDOW_US + 1)
        assert (
            market_socket.allocate(db, market_socket.WINDOW_US + 1, 1).generation
            == market_socket.WINDOW_US + 1
        )
