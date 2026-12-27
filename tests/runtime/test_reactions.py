"""Observable state, order commitments and replay cuts for quote and fill decisions."""

import json
import sqlite3
from contextlib import closing

import pytest
from qmtl import (
    Failure,
    Program,
    Recording,
    boolean,
    choose,
    closed_bar,
    fill,
    full,
    is_fill,
    lots,
    on,
    quote,
    read_strategy,
    simulate,
    state,
    timer,
    worker,
)
from qmtl_runtime.transport import encode

from examples.python.event_rules import reactions
from examples.python.operations import half_edge
from scripts.reaction_cases import (
    INPUT,
    WANT,
    declaration,
    invalid,
    late,
    observation,
    swapped,
    tape,
    verify,
)


def play(engine, raw, data):
    def run(mode):
        return engine("strategyReplay", strategy=raw, recording=data, evaluation=mode)

    result = run("reference")
    assert run("incremental") == result
    assert result["state"]["private"] == result["rows"][-1]["private"]
    return result["rows"]


def test_round_trip_owns_one_slot_and_preserves_timelines(engine):
    program = reactions()
    raw = declaration()
    assert program.wire() == raw
    raw["decision"]["reset_on_expiry"].reverse()
    assert read_strategy(encode(raw)) == Program.read(program.export()) == program
    assert engine("strategyPlan", strategy=raw)["logical"] == declaration()
    assert program.with_events(timer(100), fill("X")) == program
    data = tape()
    rows = play(engine, raw, data)
    verify(rows)
    assert [row["timer"] for row in rows[:7]] == [[41, 100]] + [[42, 110]] * 5 + [None]
    assert [row["judged"] for row in rows] == [
        True,
        True,
        True,
        False,
        False,
        False,
        True,
        False,
        True,
        True,
        True,
        True,
        False,
    ]
    # Conditional liquidity for a nonexistent order must not trigger a fill decision.
    extra = dict(data["events"][2], order="O77", conditional=True, id="F77")
    data["events"].insert(2, extra)
    assert play(engine, raw, data) == rows


def test_expiry_and_same_time_quote_in_either_order(engine):
    program = reactions()
    order = play(engine, program.wire(), swapped())
    raw = declaration()
    raw["decision"].pop("reset_on_expiry")
    legacy = play(engine, raw, tape())
    for name, rows in (("quote_first", order), ("no_reset", legacy)):
        assert [r["intent"] for r in rows[6:9]] == WANT[name]
        assert [r["private"]["version"] for r in rows[6:9]] == WANT[name + "_versions"]
    assert order[6]["timer"] == [43, 210]
    assert order[6]["command"] == legacy[8]["command"] == WANT["rows"][9][-1]
    changed = play(engine, program.reset_on_expiry("cold").wire(), tape())
    assert changed[6]["private"] == dict(version=4, values=dict(armed=True, cold=True, filled=True))
    assert changed[8]["command"] == legacy[8]["command"] and changed[9]["command"] is None
    assert program.wire() == declaration()


def test_automatic_expiry_and_explicit_restore_keep_the_original_clock(engine):
    data = late()
    for event in (None, dict(type="restore", at=[110] * 3)):
        if event:
            data["events"].insert(6, event)
        rows = play(engine, declaration(), data)
        (automatic,) = [r for r in rows if r["automatic"]]
        assert observation(automatic) == WANT["rows"][6]
        assert (
            dict(
                at_ms=automatic["event"]["at"][2],
                timer=automatic["event"]["id"],
                version=automatic["private"]["version"],
                next_intent=rows[-1]["intent"],
            )
            == WANT["automatic"]
        )
        assert observation(rows[-1]) == WANT["rows"][8]


def test_a_write_of_the_same_value_counts_once_and_early_timer_fails(engine):
    x = quote("X")
    flag = state("flag", False)
    rule = on(x, timer(100)).update(flag, boolean(False)).emit(full()).reset_on_expiry("flag")
    inputs = INPUT["events"][:1]
    rows = play(engine, rule.wire(), tape([*inputs, ["timer", 100, 41], ["timer", 100, 41]]))
    assert [r["private"]["version"] for r in rows] == [1, 2, 2]
    assert [r["intent"] for r in rows] == ["empty", "withdraw", "superseded"]
    with pytest.raises(Failure, match="early_timer"):
        play(engine, rule.wire(), tape([*inputs, ["timer", 99, 41]]))


@pytest.mark.parametrize("reason,code,port", WANT["invalid"])
def test_reject_invalid_input_before_execution(engine, reason, code, port):
    raw = invalid(reason)
    before = encode(raw)
    with pytest.raises(Failure) as err:
        read_strategy(before)
    assert (err.value.code, err.value.context["port"]) == (code, port)
    assert engine("strategyPlan", strategy=raw) == dict(rejected=code, port=port)
    assert before == encode(raw)


@pytest.mark.parametrize("bad", [None, True, "armed", {}, [False], [1], [["armed"]]])
def test_reset_shape_is_checked_at_the_boundary(engine, bad):
    raw = declaration()
    raw["decision"]["reset_on_expiry"] = bad
    with pytest.raises(Failure, match="invalid_port"):
        read_strategy(encode(raw))
    with pytest.raises(Failure):
        engine("strategyPlan", strategy=raw)


def test_edits_cannot_discard_dependencies():
    original = reactions()
    for events, at in (((timer(10),), "fill"), ((fill("X"),), "expiry")):
        with pytest.raises(Failure, match="unsupported_trigger") as err:
            original.with_events(*events)
        assert err.value.context["port"] == at
    with pytest.raises(Failure, match="unsupported_trigger"):
        closed_bar("X").target(choose(is_fill(), lots(1), lots(0)))
    assert original.wire() == declaration()


def test_negotiation_checks_actual_terms_in_all_branches(world):
    _, w = world
    w._session._missing |= {"strategy-reactions@1"}
    x = quote("X")
    # These names are identifiers and not operations or event tests.
    rule = (
        on(x, fill("X"), timer(100))
        .update(state("op", False), boolean(True))
        .update(state("is_fill", False), boolean(False))
    )
    dead = rule.choose(boolean(False), choose(is_fill(), full(), full()), full())
    updated = rule.update(state("flag", False), is_fill()).emit(full())
    for consumer, change in (
        ("/decision/reset_on_expiry", rule.emit(full()).reset_on_expiry("op")),
        ("/decision/output/2/1", dead),
        ("/decision/updates/0/2", updated),
    ):
        with pytest.raises(Failure, match="unsupported_capability") as exc:
            w.submit(change, data=Recording(tape(INPUT["events"][:2])))
        assert exc.value.context == {"port": WANT["features"][1], "consumer": consumer}
    assert not w.requests()
    w._session._missing |= {"operations@1"}
    assert w.submit(rule.emit(full()), data=Recording(tape(INPUT["events"][:2]))).summary()[
        "complete"
    ]


@pytest.mark.parametrize("stage,n", [("first_record", 2), ("first_expiry", INPUT["stop_after"])])
def test_old_timer_or_expired_state_survives_worker_restart(world, stage, n):
    owner, w = world
    data = Recording(tape())
    rule = reactions()
    expected = w.submit(rule, data=data, request_id="same")
    verify(expected.result()["rows"])
    assert (
        expected.receipt
        == w.submit(read_strategy(rule.export()), data=data, request_id="same").receipt
    )
    with pytest.raises(Failure, match="request_conflict"):
        w.submit(rule.reset_on_expiry("cold"), data=data, request_id="same")
    owner.operate("dag", dict(op="hold_stage", stage=stage))
    before = w.submit(rule, data=data, action=simulate, placement=worker)
    partial = before.result()
    assert not partial["complete"] and len(partial["rows"]) == n
    owner.stop("dag", crash=True)
    owner.start("dag")
    recovered = w.lookup(before.request_id)
    assert recovered.result()["rows"] == partial["rows"]
    assert recovered.receipt == before.receipt
    result = recovered.resume().result()
    assert result == recovered.resume().result()
    assert result["complete"] and not result["trading"]
    assert result["rows"] == expected.result()["rows"]
    assert partial["rows"] == result["rows"][:n]
    assert result["orders"] == expected.result()["hypothetical"]
    verify(result["rows"])


def test_expiry_runs_no_operation_and_preserves_the_next_call_cut(world):
    owner, w = world
    w.register(half_edge)
    raw = declaration()
    # The same operation is selected only for the two armed quotes.
    raw["decision"]["output"][3][2][2] = ["op", half_edge.spec.wire(), ["ticks", 8]]
    rows = w.submit(read_strategy(encode(raw)), data=Recording(tape())).result()["rows"]
    assert [observation(r) for r in rows] == WANT["rows"]
    calls = [(n, r["calls"]) for n, r in enumerate(rows, 1) if r.get("calls")]
    assert [n for n, _ in calls] == [2, 10]
    for n, [call] in calls:
        assert call["arguments"] == [8] and call["result"] == 4
    # Select the operation for the first time after expiry, then stop before
    # its reply. The committed public receipt only retains the call key.
    bid = raw["decision"]["output"][3][2]
    bid[2] = ["choose", ["previous", "filled"], bid[2], ["read", "X.bid"]]
    owner.operate("dag", dict(op="hold_stage", stage="first_call"))
    run = w.submit(read_strategy(encode(raw)), data=Recording(tape()), action=simulate)
    prior = run.result()["rows"]
    assert len(prior) == 9 and prior[-1]["private"]["version"] == 5
    owner.stop("dag", crash=True)
    with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db:
        (blob,) = db.execute(
            "select waiting from paper_invocations where run=?", (run.run,)
        ).fetchone()
    (pending,) = json.loads(blob)
    assert pending["cut"]["state"] == 5 and pending["cut"]["position"] == 10
    owner.start("dag")
    final = run.resume().result()
    assert final["complete"] and final == run.resume().result()
    assert [observation(r) for r in final["rows"]] == WANT["rows"]
    assert [call["key"] for r in final["rows"] for call in r.get("calls", [])] == [pending["key"]]
