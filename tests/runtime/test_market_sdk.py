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
        for path, new in [
            (["receipt", "graph"], "f" * 64),
            (["receipt", "plan", "requested"], 1),
            (["receipt", "plan", "version"], 2),
            (["progress", "active"], 1),
            (["progress", "groups", 0, "active"], 1),
            (["progress", "groups", 0, "symbols"], ["ETHUSDT"]),
            (["progress", "symbols"], {}),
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
