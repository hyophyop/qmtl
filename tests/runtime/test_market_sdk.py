"""End-to-end acceptance is offline until explicit resume of a nonterminal run."""

import asyncio
from copy import deepcopy

import pytest
from qmtl import AsyncSession, Binance, Failure, Session
from qmtl.session import _validated_run

from examples.python.market_data import plans


def test_plan_only_and_bound_receipts(tmp_path):
    with Session.local(tmp_path) as session:
        assert session.ready()["actions"]["receive"] == "ready"
        report = plans(session)
        assert report["stopped"] == "complete"
        assert [r["plan"]["requested"] for r in report["plans"]] == [1, 1, 4, 1, 1, 12]
        assert len({r["graph"] for r in report["plans"]}) == 2
        source = Binance.book_ticker("BTCUSDT").latest(10, 0)
        with pytest.raises(Failure, match="forbidden"):
            session.submit_wire(source.wire(), request_id="forbidden", world="paper")
        with pytest.raises(Failure, match="unsupported_channel"):
            raw = source.wire()
            raw["logical"]["source"]["channel"] = "trade"
            session.submit_wire(raw, request_id="trade")
        with pytest.raises(Failure, match="unsupported_observation"):
            raw = source.wire()
            raw["logical"]["observation"]["policy"] = "each_event"
            session.submit_wire(raw, request_id="unsupported")
        req = dict(op="trace", request_id="market-example-2")
        value = session.trace(req["request_id"])
        assert not value["progress"]["new_exposure_allowed"]
        replay = deepcopy(value)
        run = replay["receipt"]["run"]
        page_request = dict(op="trace", run=run, page=dict(symbol="BTCUSDT", cursor=None, limit=1))
        seal = "c" * 64
        row = dict(ordinal=1, kind="apply", value={}, digest=seal)
        replay["progress"]["trace"]["page"] = dict(
            symbol="BTCUSDT", after=0, through=1, rows=[row], next=None, digest=seal
        )
        for kind, payload in [
            ("apply", {}),
            ("pick", {"quote": {"s": "BTCUSDT"}}),
            ("hold", {"reason": "queue_overflow", "from": 49, "through": 47}),
        ]:
            row.update(kind=kind, value=payload)
            with pytest.raises(Failure, match="invalid_response"):
                _validated_run(replay, page_request, session.project)
        for path, new in [
            (["receipt", "graph"], "f" * 64),
            (["receipt", "plan", "requested"], 1),
            (["receipt", "plan", "version"], 2),
            (["progress", "active"], 1),
            (["progress", "groups", 0, "active"], 1),
            (["progress", "groups", 0, "symbols"], ["ETHUSDT"]),
            (["progress", "symbols"], {}),
            (["progress", "state"], "following"),
            (["progress", "symbols", "BTCUSDT", "observable"], True),
            (["progress", "symbols", "BTCUSDT", "state"], "wide"),
            (["progress", "symbols", "BTCUSDT", "state"], "waiting_input"),
            (["progress", "trace", "observation", "ttl_us"], 1),
            (["progress", "trace", "access_version"], 99),
            (["progress", "trace", "policy_version"], True),
            (["progress", "trace", "symbols"], {}),
            (["progress", "new_exposure_allowed"], True),
            (["progress", "trace", "send"], "live"),
            (["grant", "trade"], True),
            (["grant", "action"], "receive"),
        ]:
            bad = deepcopy(value)
            target = bad
            for k in path[:-1]:
                target = target[k]
            target[path[-1]] = new
            with pytest.raises(Failure, match="invalid_response"):
                _validated_run(bad, req, session.project)
    with Session.local(tmp_path) as again:
        assert again.resume("market-example-0")["progress"]["complete"]
        assert again.trace(req["request_id"])["receipt"] == value["receipt"]


def test_async_registration_and_stop_by_run(tmp_path):
    async def exercise():
        async with await AsyncSession.local(tmp_path) as session:
            response = await session.register_market(
                Binance.book_ticker("BTCUSDT").latest(100, 1), request_id="public"
            )
            closed = await session.unsubscribe(run=response["receipt"]["run"])
            assert closed["progress"]["complete"] and closed["progress"]["active"] == 0
            assert (await session.resume("public"))["progress"]["complete"]
            page = await session.market_history(run=closed["receipt"]["run"], symbol="BTCUSDT")
            assert page["progress"]["trace"]["page"]["rows"] == []
            with pytest.raises(Failure, match="wrong_scope"):
                await session.market_history("public", symbol="ETHUSDT")

    asyncio.run(exercise())


def test_inactive_group_cannot_borrow_a_second_groups_observation():
    from qmtl.market_response import matches

    plan = Binance.book_ticker(["BTCUSDT", "SOLUSDT"], shards=2).latest(50, 1)
    receipt = dict(plan=plan.plan(), graph=plan.graph, run="r")
    waiting = dict(state="inactive", observable=False)
    wide = dict(state="wide", observable=True, position=41, decision_count=1, expires_us=150)
    groups = [
        dict(
            symbols=["BTCUSDT"],
            active=0,
            paths=[dict(connection=1, generation=None, reason="connecting")],
        ),
        dict(symbols=["SOLUSDT"], active=1, paths=[dict(connection=1, generation=3, reason=None)]),
    ]
    progress = dict(
        groups=groups,
        graph=plan.graph,
        run="r",
        trading=False,
        new_exposure_allowed=False,
        state="following",
        active=1,
        requested=2,
        complete=False,
        symbols={"BTCUSDT": waiting, "SOLUSDT": wide},
    )
    assert matches(receipt, progress, {"op": "lookup"}, {"version": 1})
    progress["symbols"]["BTCUSDT"] = wide
    assert not matches(receipt, progress, {"op": "lookup"}, {"version": 1})
    progress["symbols"]["BTCUSDT"] = dict(state="source_conflict_market", observable=False)
    assert not matches(receipt, progress, {"op": "lookup"}, {"version": 1})
    progress["state"] = "recovery_required"
    assert matches(receipt, progress, {"op": "lookup"}, {"version": 1})
