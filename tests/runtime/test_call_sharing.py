"""Check event identity, first demand, observation evidence and held replies."""

import json
import sqlite3
from contextlib import closing

import pytest
from qmtl import (
    Failure,
    Program,
    Recording,
    bid,
    boolean,
    choose,
    full,
    lots,
    minutes,
    on,
    quote,
    read_strategy,
    simulate,
    state,
    ticks,
    timer,
    worker,
)
from qmtl_runtime.invocations import Pending
from qmtl_runtime.transport import encode

from examples.python.operations import half_edge, handler, repeated
from scripts.sharing_cases import INPUT, WANT, declaration, tape, verify, without_calls


def replay(engine, program):
    args = dict(strategy=program.wire(), recording=tape())
    out = engine("strategyReplay", evaluation="reference", **args)
    assert out == engine("strategyReplay", evaluation="incremental", **args)
    return out["rows"]


def counts(rows):
    return [len(r.get("calls", [])) for r in rows]


def test_opt_in_reuses_one_call_preserving_edge_and_private_state(engine):
    legacy = repeated()
    shared = legacy.share_calls()
    assert shared.wire() == declaration()
    assert legacy.wire() == declaration(False)
    assert engine("strategyPlan", strategy=shared.wire())["logical"] == declaration()
    assert read_strategy(shared.export()) == Program.read(legacy.export()).share_calls() == shared
    assert shared.share_calls().separate_calls() == legacy
    before, after = (replay(engine, p) for p in (legacy, shared))
    verify(before, "separate", journal=False)
    verify(after, journal=False)
    assert without_calls(before) == without_calls(after)
    assert after[0]["edge"] == 5 and after[3]["edge"] == 4
    assert (
        shared.with_events(timer(20)).reset_on_expiry("previous").wire()["decision"]["share_calls"]
        == INPUT["sharing"]
    )


def test_equal_values_are_insufficient_when_tree_or_version_differs(engine):
    raw = declaration()
    arg = raw["decision"]["output"][1][2][1]
    for case in ("different_tree", "different_version"):
        arg[1] = list(INPUT["operation"])
        arg[2] = INPUT["argument"]
        if case == "different_tree":
            arg[2] = INPUT["alternative"]
        else:
            arg[1][1] = INPUT["other_version"]
        rows = replay(engine, read_strategy(encode(raw)))
        assert counts(rows) == WANT[case]
        for i, row in enumerate(rows):
            if row.get("calls"):
                first, second = row["calls"]
                assert first["arguments"] == second["arguments"] == [WANT["input"][i]]
                assert first["operation"] == INPUT["operation"]
                assert second["operation"] == arg[1]


def test_first_demand_order_and_nested_evidence(engine):
    x = quote("X")
    inner = half_edge(x.ask - x.bid + ticks(1))
    outer = half_edge(inner)
    p = (
        on(x)
        .update(state("z", False), outer >= ticks(1))
        .update(state("a", True), inner >= ticks(3))
        .choose(outer >= ticks(1), full(), full())
    )
    plain = replay(engine, p)
    shared = replay(engine, p.share_calls())
    assert without_calls(shared) == without_calls(plain)
    assert [[c["arguments"][0] for c in r.get("calls", [])] for r in shared] == WANT["nested"]
    # Sequential state consumers are evaluated in canonical key order.
    p = (
        on(x)
        .update(state("z", False), half_edge(ticks(7)) >= ticks(3))
        .update(state("a", True), half_edge(ticks(8)) >= ticks(3))
        .choose(half_edge(ticks(8)) >= ticks(3), full(), full())
        .share_calls()
    )
    raw = p.wire()
    raw["decision"]["updates"].reverse()
    assert engine("strategyPlan", strategy=raw)["logical"] == p.wire()
    assert [c["arguments"][0] for c in replay(engine, p)[0]["calls"]] == [8, 7]


def test_missing_or_unselected_inputs_do_not_issue_calls(engine):
    x = quote("X")
    edge = half_edge(minutes("X").closed(30).range_ticks())
    inactive = half_edge(x.ask - x.bid)
    for name, expr in (("skipped", choose(boolean(False), inactive, ticks(3))), ("missing", edge)):
        ok = expr >= ticks(1)
        p = (
            on(x)
            .update(state("seen", False), ok)
            .choose(ok, full(bid("buy", x.bid, lots(1))), full())
        )
        shared = p.share_calls()
        rows = replay(engine, shared)
        assert counts(rows) == WANT[name]
        assert rows == replay(engine, p)
        if name == "missing":
            assert shared.window(40).separate_calls() == p.window(40)
            assert shared.window(40) != p.window(40)
            assert rows[-1]["private"]["version"] == 0
    # A skipped first occurrence cannot prevent the first real demand.
    test = inactive >= ticks(2)
    rule = on(x).update(state("seen", False), choose(boolean(False), test, boolean(False)))
    assert counts(replay(engine, rule.choose(test, full(), full()).share_calls())) == WANT["shared"]


def refused(engine, raw, pair):
    code, port = pair
    with pytest.raises(Failure) as err:
        read_strategy(encode(raw))
    assert (err.value.code, err.value.context["port"]) == (code, port)
    assert engine("strategyPlan", strategy=raw) == dict(rejected=code, port=port)


@pytest.mark.parametrize("bad", INPUT["invalid"])
def test_reject_unknown_policy_before_execution(engine, bad):
    raw = declaration()
    raw["decision"]["share_calls"] = bad
    refused(engine, raw, WANT["invalid"])


def test_sharing_requires_a_registered_expression_in_composition(engine):
    x = quote("X")
    for p, kind in ((handler(), "invalid"), (on(x).emit(full()), "empty")):
        with pytest.raises(Failure, match=WANT[kind][0]):
            p.share_calls()
        raw = p.wire()
        raw["decision"]["share_calls"] = INPUT["sharing"]
        refused(engine, raw, WANT[kind])
    only_call = on(x).choose(half_edge(x.ask) >= ticks(1), full(), full()).share_calls()
    with pytest.raises(Failure, match="missing_port"):
        only_call.with_condition(boolean(True))


def test_preflight_and_run_identity(world):
    _, w = world
    p = repeated()
    w.register(half_edge)
    w._session._missing |= {WANT["feature"]}
    with pytest.raises(Failure, match="unsupported_capability") as err:
        w.submit(p.share_calls(), request_id="same")
    assert err.value.context["port"] == WANT["feature"]
    assert not w.requests()
    baseline = w.submit(p, request_id="same")
    w._session._missing -= {WANT["feature"]}
    with pytest.raises(Failure, match="request_conflict"):
        w.submit(p.share_calls(), request_id="same")
    first = w.submit(p.share_calls(), request_id="other")
    assert (
        first.receipt
        == w.submit(read_strategy(p.share_calls().export()), request_id="other").receipt
    )
    old = baseline.result()["rows"]
    rows = first.result()["rows"]
    assert set(verify(old, "separate")).isdisjoint(verify(rows))
    assert without_calls(old) == without_calls(rows)


@pytest.mark.parametrize("stage,n", [("first_call", 0), ("first_result", 1)])
def test_late_reply_and_recovery_commit_once(world, stage, n):
    owner, w = world
    w.register(half_edge)
    owner.operate("dag", dict(op="hold_stage", stage=stage))
    run = w.submit(
        repeated().share_calls(), data=Recording(tape()), action=simulate, placement=worker
    )
    partial = run.result()
    assert not partial["complete"] and len(partial["rows"]) == n
    owner.stop("dag", crash=True)
    if not n:
        with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db:
            (blob,) = db.execute(
                "select waiting from paper_invocations where run=?", (run.run,)
            ).fetchone()
        (request,) = json.loads(blob)
        assert request["cut"]["state"] == WANT["before"][0] and request["cut"]["position"] == 1
        pending = Pending.read(request)
        reply = dict(request, result=WANT["result"][0], received=request["deadline"])
        assert pending.receive(dict(reply, received=request["deadline"] + 1)) is pending
        assert pending.receive(dict(reply, run="other")) is pending
        accepted = pending.receive(reply)
        assert accepted is not pending and accepted.receive(reply) is accepted
    owner.start("dag")
    restored = run.resume().result()
    assert restored == run.resume().result() and restored["complete"] and not restored["trading"]
    assert not restored["trace"]["pending"] and restored["rows"][:n] == partial["rows"]
    keys = verify(restored["rows"])
    assert partial["trace"]["pending"] == keys[: 1 - n]
    assert len(restored["orders"]) == 2
