"""Executable examples from the authoring contract across a real world."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from qmtl import (
    Failure,
    Full,
    Session,
    Ticks,
    bid,
    full,
    lots,
    on,
    operation,
    quote,
    read_strategy,
    simulate,
    state,
    ticks,
    worker,
)
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.owner import profile
from qmtl_runtime.transport import encode

from examples.python.operations import confirm_bid, half_edge, handler, pair, third, two

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "operations.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
AUTHOR = json.loads((ROOT / "strategy_authoring.json").read_bytes())["expected"]


@pytest.fixture
def world(tmp_path, kernel_path):
    with Deployment(
        tmp_path / "project", kernel_path, mode="distributed", diagnostics=True
    ) as owner:
        path = tmp_path / "profile.json"
        path.write_bytes(encode(profile(owner.client(), owner.mode)))
        path.chmod(0o600)
        with Session.connect(path) as s:
            yield owner, s.world("paper")


def test_declared_computations_validate_types_and_effects_without_calling():
    for i, f in enumerate((half_edge, confirm_bid, third, two)):
        assert f.spec.wire() == DATA["programs"][i]
    assert [half_edge(Ticks(x)).value for x in DATA["floor"]] == WANT["half"]
    assert [third(Ticks(x)).value for x in DATA["floor"]] == WANT["third"]
    assert confirm_bid(True, True, Ticks(4)) == (True, Full.bid("buy", Ticks(4), 1))
    assert confirm_bid(False, True, Ticks(4)) == (True, Full.empty())

    def side_effect(x: Ticks) -> Ticks:
        raise AssertionError("not eligible for registration")

    def trunc(x: Ticks) -> Ticks:
        return Ticks(int(x.value / 2))

    def not_ticks(x: bool) -> Ticks:
        return Ticks(x.value // 2)

    for fn in (side_effect, trunc, not_ticks):
        with pytest.raises(Failure):
            operation("unsafe.fn", version=1)(fn)
    for program in (pair(), handler(), pair(third), handler(two)):
        assert read_strategy(program.export()) == program
    with pytest.raises(Failure, match="type_mismatch"):
        half_edge(lots(1))
    with pytest.raises(Failure, match="type_mismatch"):
        handler(half_edge)
    with pytest.raises(Failure, match="unauthorized_effect"):
        on(quote("X")).handle(
            confirm_bid,
            state=state("prior", False),
            inputs=(ticks(1) >= ticks(0), ticks(4)),
            slots=("sell",),
        )


def test_register_requires_a_build_binding_and_keeps_semantic_versions_immutable(world):
    owner, w = world
    with pytest.raises(Failure, match="no_artifact") as f:
        w.submit(pair(third), data=books())
    assert f.value.context["port"] == "edge" and w.requests() == ()
    spec = w.register(third)
    assert spec == w.register(third)
    assert spec["semantic"] == third.spec.wire() and spec["build"]

    @operation("lab.third", version=1)
    def wrong(x: Ticks) -> Ticks:
        return Ticks(x.value // 2)

    with pytest.raises(Failure, match="conflicting_registration"):
        w.register(wrong)
    owner.stop("gateway", crash=True)
    owner.start("gateway")
    stored = w.registry().unary("lab.third", 1)
    assert pair(stored) == pair(third)
    plan = w.explain(pair(stored), data=books())
    assert plan.details["plan"]["operations"] == [spec]
    assert [
        [c["placement"], c["kernel_exchanges"], c["new_processes"], c["elapsed_ns"]]
        for c in plan.details["placements"]
    ] == WANT["placements"]
    assert plan.submit().summary()["complete"]
    owner.operate("world", dict(op="permission", subject="researcher", read=False))
    with pytest.raises(Failure, match="read_revoked"):
        w.register(two)


def books():
    from qmtl import Recording
    from qmtl_runtime.catalog import example

    tape = example(gap=False)
    tape["history"] = []
    tape["events"] = [
        dict(type="quote", session="day", market=m, seq=seq, at=[t] * 3, bid=b, ask=a)
        for m, seq, t, b, a in DATA["books"]
    ]
    return Recording.read(encode(tape))


def test_two_price_cuts_share_no_future_or_duplicate_calls(world):
    _, w = world
    rule = pair()
    baseline = w.submit(rule, data=books())
    replay = w.submit(rule, data=books(), action=simulate, placement=worker)
    assert baseline.receipt["graph"] == replay.receipt["graph"]
    for run in [baseline, replay]:
        rows = run.result()["rows"]
        assert [r["intent"] for r in rows] == WANT["intents"]
        assert [r["calls"][0]["result"] if r.get("calls") else None for r in rows] == WANT["edge"]
        assert all(len(r.get("calls", [])) <= 1 for r in rows)
        assert run.summary()["complete"]


def test_handler_invoked_once_for_both_outputs_and_never_on_gap(world):
    _, w = world
    for fn in (confirm_bid, two):
        w.register(fn)
        answer = w.submit(handler(fn)).result()
        rows = answer["rows"]
        assert [r["intent"] for r in rows] == AUTHOR["confirmed_results"]
        calls = [(r, c) for r in rows for c in r.get("calls", [])]
        assert [
            [r["event"]["seq"], *c["arguments"], c["result"][0], c["result"][1][0]]
            for r, c in calls
        ] == AUTHOR["handler"]["calls"]
        assert [r["lots"] for r in rows if r["intent"] == "bid"] == [fn.spec.parameter] * 2
        assert len(calls) == WANT["calls"]
        gap = w.submit(handler(fn), data="gap").result()
        assert all(
            r["intent"] in ("unavailable", "duplicate") and not r.get("calls") for r in gap["rows"]
        )
        assert gap["snapshot"]["private"]["version"] == 0


@pytest.mark.parametrize(
    "stage,n",
    [("first_call", 0), ("first_result", 1), ("first_transition", 1), ("first_record", 3)],
)
def test_resume_with_pending_and_committed_work(world, stage, n):
    owner, w = world
    owner.operate("dag", dict(op="hold_stage", stage=stage))
    run = w.submit(handler(), action=simulate, placement=worker)
    cut = run.result()
    assert not cut["complete"] and len(cut["rows"]) == n
    owner.stop("dag", crash=True)
    owner.start("dag")
    ready = w.lookup(run.request_id)
    assert ready.result()["rows"] == cut["rows"]
    final = ready.resume().result()
    assert ready.resume().result() == final and final["complete"]
    assert len(final["orders"]) == 2
    assert len({c["key"] for r in final["rows"] for c in r.get("calls", [])}) == WANT["calls"]
    assert [r["event"]["seq"] for r in final["rows"] if r["intent"] == "bid"] == WANT["confirmed"]


def test_partial_state_result_and_registration_corruption_are_held(world):
    import sqlite3
    from contextlib import closing

    owner, w = world
    w.register(two)
    complete = w.submit(handler(two), action=simulate)
    owner.operate("dag", dict(op="hold_stage", stage="first_call"))
    trials = [w.submit(handler(two), action=simulate) for _ in range(6)]
    assert all(len(r.result()["trace"]["pending"]) == 1 for r in trials)
    owner.stop("dag", crash=True)
    with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db, db:
        waiting = db.execute(
            "select waiting from paper_invocations where run=?", (trials[2].run,)
        ).fetchone()[0]
        for run, contents in zip(trials[:2], [b"[]", waiting], strict=True):
            db.execute("update paper_invocations set waiting=? where run=?", (contents, run.run))
        db.execute("update paper_invocations set position=2 where run=?", (trials[2].run,))
        db.execute("delete from paper_invocations where run=?", (trials[3].run,))
        db.execute("update paper_invocations set proof='bad' where run=?", (trials[4].run,))
        db.execute("update paper_invocations set waiting=? where run=?", (waiting, complete.run))
    owner.start("dag")
    for run in [complete, *trials[:5]]:
        for handle in (w.lookup(run.request_id), run.resume()):
            assert handle.summary()["state"] == "recovery_required"
            assert not handle.summary()["complete"]
    owner.stop("gateway", crash=True)
    with closing(sqlite3.connect(owner.data / "gateway/state.sqlite")) as db, db:
        db.execute(
            "update operation_builds set binding=? where name=?",
            (encode(half_edge.spec.binding()), two.spec.name),
        )
    owner.start("gateway")
    with pytest.raises(Failure, match="recovery_required"):
        trials[-1].resume()
    assert not w.lookup(trials[-1].request_id).summary()["complete"]


def test_corrupt_package_and_unsupported_features_leave_no_request(world):
    _, w = world
    client = w._session
    package = third.package()
    package["checks"][1][1] = 0
    with pytest.raises(Failure, match="verification_failed"):
        client._call(dict(op="register_operation", world="paper", package=package))
    with pytest.raises(Failure, match="no_artifact"):
        w.registry().unary("lab.third", 1)
    client._has_operations = False
    for invoke in (
        lambda: w.register(third),
        w.registry,
        lambda: w.submit(handler()),
        lambda: w.submit(pair(), data=books()),
    ):
        with pytest.raises(Failure, match="unsupported_capability") as exc:
            invoke()
        assert exc.value.context["port"] == WANT["feature"]
    assert w.requests() == ()
    assert w.submit(on(quote("X")).emit(full())).summary()["complete"]


def test_already_applied_fill_before_another_call_is_never_reversed(world):
    from qmtl import Recording
    from qmtl_runtime.catalog import example

    owner, w = world
    tape = example(gap=False)
    tape["events"][3:3] = [
        dict(type="fill", market="X", order="O8", id="F8", lots=1, at=[21, t, t], conditional=False)
        for t in [21, 22]
    ]
    owner.operate("dag", dict(op="hold_stage", stage="first_record"))
    run = w.submit(handler(), action=simulate, data=Recording.read(encode(tape)))
    assert len(run.result()["orders"]) == 1
    owner.stop("dag", crash=True)
    owner.start("dag")
    final = run.resume().result()
    assert run.resume().result() == final and final["complete"]
    assert final["snapshot"]["inventory"] == 2
    assert len(final["orders"]) == 1
    assert all(not r.get("calls") for r in final["rows"] if r["event"]["type"] == "fill")
    assert len([r for r in final["rows"] if r.get("calls")]) == WANT["calls"]


def test_same_time_is_an_input_cut_not_just_a_lazy_branch(kernel_path):
    from qmtl_runtime.kernel import Kernel

    x, y = quote("X"), quote("Y")
    # Guard is true with or without the peer. Without a valid comparison cut
    # neither private state nor intent may advance, even on this selected arm.
    cell = state("seen", initial=False)
    p = (
        on(x)
        .aligned(y)
        .update(cell, x.ask >= x.bid)
        .choose(
            x.ask >= x.bid,
            full(bid("buy", x.bid, lots(1))),
            full(bid("buy", half_edge(y.bid), lots(1))),
        )
    )
    with Kernel(kernel_path) as k:
        for mode in ("reference", "incremental"):
            out = k("strategyReplay", strategy=p.wire(), recording=books().wire(), evaluation=mode)
            before, stale = out["rows"][1], out["rows"][3]
            assert [
                [r["event"]["market"], r["event"]["seq"], r["private"]["version"]]
                for r in (before, stale)
            ] == WANT["outside_branch"]
            assert before["intent"] == "bid"
            assert stale["intent"] == "unavailable" and stale["command"] is None
            assert before["private"] == stale["private"] and not stale.get("calls")


def test_explicit_portable_usage_and_handler_clocks(kernel_path):
    from qmtl import op
    from qmtl_runtime.catalog import example
    from qmtl_runtime.kernel import Kernel
    from qmtl_runtime.requirements import history_for

    assert op(half_edge, {"delta": ticks(-3)}, {}).wire() == half_edge(ticks(-3)).wire()
    assert handler().window(16).wire()["decision"]["state"] == ["previous", False]
    assert history_for(handler().window(16).wire()) == 16
    tape = example(gap=False)
    choice = handler().wire()
    with Kernel(kernel_path) as k:

        def bad(spec, code, at):
            assert k("strategyPlan", strategy=spec) == dict(rejected=code, port=at)

        bad(dict(choice, triggers=["fill", "quote"]), "unsupported_trigger", "triggers")
        bad(
            dict(choice, decision=dict(choice["decision"], handler=half_edge.spec.wire())),
            "type_mismatch",
            "handler",
        )
        bad(
            dict(choice, decision=dict(choice["decision"], inputs=[["bool", True], ["lots", 1]])),
            "type_mismatch",
            "price",
        )
        assert k("strategyReplay", strategy=choice, recording=tape, evaluation="reference") == k(
            "strategyReplay", strategy=choice, recording=tape, evaluation="incremental"
        )


def test_unsupported_shape_effects_and_registry_collisions():
    import sqlite3
    from contextlib import closing

    from qmtl_runtime.operation_catalog import Catalog

    with closing(sqlite3.connect(":memory:")) as db:
        catalog = Catalog(db)
        catalog.register("A", third.package())
        assert third.spec.binding() not in catalog.entries("B")
        with pytest.raises(Failure, match="no_artifact"):
            catalog.require(
                "B", {"operations": [third.spec.binding()], "strategy": pair(third).wire()}
            )
        with pytest.raises(Failure, match="conflicting_registration"):
            catalog.register(
                "A", dict(third.package(), semantic=[half_edge.spec.name, 1, "floor_div", 3])
            )
        with pytest.raises(Failure, match="unsupported_operation"):
            catalog.register("B", dict(semantic=["lab.open", 1, "callback", 1], checks=[]))


def test_async_sdk_registers_same_build_and_queries_original(world):
    import asyncio

    from qmtl import AsyncSession

    _, sync = world
    w = AsyncSession(sync._session).world("paper")

    async def run():
        assert await w.register(two) == two.spec.binding()
        registry = await w.registry()
        assert registry.handler("lab.confirm", 1) == two
        plan = await w.explain(handler(two), data="day1", placement=worker)
        assert plan.details["history"] == 30
        handle = await plan.submit()
        return handle.request_id, await handle.result()

    key, result = asyncio.run(run())
    assert result == sync.lookup(key).result() and result["complete"]
