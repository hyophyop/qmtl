"""Readiness belongs to demanded inputs and their consumers at one application cut."""

from copy import deepcopy
from itertools import permutations

import pytest

from examples.python.event_rules import aligned_outputs
from examples.python.operations import half_edge, third
from qmtl import (
    Failure, Program, Recording, bid, choose, explain, full, lots, minutes, on, quote, state, ticks,
)
from qmtl.run_progress import rows_match
from qmtl.world import _matches
from qmtl_runtime.checkpoint import verify_history
from qmtl_runtime.comparison_reply import check
from qmtl_runtime.operation_rules import used
from qmtl_runtime.requirements import history_for
from qmtl_runtime.transport import encode
from scripts.aligned_output_cases import DATA, WANT, invalid, invalid_receipts, tape, verify


def replay(engine, program, data):
    logical = program.wire()
    assert engine("strategyPlan", strategy=logical)["logical"] == logical
    request = dict(strategy=logical, recording=data)
    rows = engine("strategyReplay", evaluation="reference", **request)
    assert rows == engine("strategyReplay", evaluation="incremental", **request)
    verify_history(logical, rows["rows"])
    return rows["rows"]


def test_independent_writes_and_orders_on_the_same_cut(engine):
    p = aligned_outputs()
    assert p.wire() == DATA["declaration"] and Program.read(p.export()) == p
    assert history_for(p.wire()) == 1
    feature, first, _ = WANT["feature"]
    assert explain(p)["required_features"] == [["strategy@3", "/ir"], [feature, first]]
    rows = replay(engine, p, tape())
    verify(rows)
    assert rows[13]["blocked"] == "cancel_pending"
    assert rows[14]["inventory"] == rows[15]["inventory"] == 2
    assert rows[16]["available"] == 5
    for n in range(1, len(rows) + 1):
        data = tape()
        data["events"] = data["events"][:n]
        assert replay(engine, p, data) == rows[:n]


@pytest.mark.parametrize("case,code,port", WANT["invalid"])
def test_untrusted_wiring_rejected_at_the_same_site(engine, case, code, port):
    raw = invalid(case)
    before = encode(raw)
    with pytest.raises(Failure) as caught:
        Program.read(before)
    assert (caught.value.code, caught.value.context["port"]) == (code, port)
    assert engine("strategyPlan", strategy=raw) == dict(rejected=code, port=port)
    assert encode(raw) == before


def test_shared_expression_keeps_every_result_and_public_occurrence(engine):
    x, y = quote("X"), quote("Y")
    guard = (y.bid >= x.bid) & (minutes("X").closed(1).range_ticks() <= ticks(7))
    rule = on(x).aligned_inputs(y)
    for i in range(32):
        rule = rule.update(state(f"s{i}", False), guard).observe(f"v{i}", guard)
    program = rule.emit(full())
    assert sum(node is guard for node in program.expressions()) == 64
    # Builder writes retain insertion order. The wire sorts s10 before s2.
    restored = Program.read(program.export())
    assert restored.export() == program.export()
    assert restored.rule.outputs == program.rule.outputs
    assert history_for(program.window(2).wire()) == 2
    assert program.window(2).window(1) == program
    data = tape()
    first, _, aligned = replay(engine, program, data | {'events': data['events'][:3]})
    assert len(first["outputs"]) == len(aligned["outputs"]) == 32
    assert all(item[0] == "unavailable" for item in first["outputs"].values())
    assert all(item[0] == "emit" for item in aligned["outputs"].values())
    assert aligned["private"]["version"] == 1
    for i in range(32):
        assert aligned["private"]["values"][f"s{i}"] == aligned["outputs"][f"v{i}"][1]


def test_canonical_order_does_not_bind_a_market_or_move_a_dependency(engine):
    target = aligned_outputs()
    moved = target.with_markets("Y", "X")
    assert moved.with_markets("X", "Y") == target
    assert [p[0] for p in moved.wire()["ports"]] == ["X.bid", "Y.bid", "Y.inventory", "Y.minute"]
    assert moved.wire()["decision"]["outputs"][0][2] == [
        "subtractTicks@1", ["read", "X.bid"], ["read", "Y.bid"]
    ]
    document = moved.wire()
    for order in permutations(document["decision"]["outputs"]):
        document["decision"]["outputs"] = list(order)
        assert Program.read(encode(document)) == moved
        assert engine("strategyPlan", strategy=document)["logical"] == moved.wire()
    wider = target.window(2)
    assert history_for(wider.wire()) == 2 and wider.window(1) == target
    assert wider.wire()["decision"]["outputs"][-1][2][2] == 2
    with pytest.raises(Failure, match="unsupported_alignment"):
        target.with_markets("X")


def test_read_only_result_cannot_hold_an_independent_order_or_borrow_state(engine):
    x, y = quote("X"), quote("Y")
    cold = state("seen", False)
    data = tape()
    data["history"] = []
    data["events"] = data["events"][:3]
    order = full(bid("buy", x.bid, lots(1)))
    base = (
        on(x).aligned_inputs(y)
        .observe("seen", cold.value)
        .observe("peer", y.bid)
        .observe("bars", minutes("X").closed(2).range_ticks())
        .update(cold, y.bid >= ticks(6))
        .emit(order)
    )
    first, peer, next_row = replay(engine, base, data)
    assert first["intent"] == "bid" and first["private"]["version"] == 0
    assert first["outputs"]["peer"] == ["unavailable", "alignment", None]
    assert first["outputs"]["bars"][0] == "unavailable"
    assert first["outputs"]["seen"] == next_row["outputs"]["seen"] == ["emit", False]
    assert "outputs" not in peer and next_row["private"]["values"] == {"seen": True}
    assert history_for(base.wire()) == 2
    assert next_row["command"] is None and next_row["reserved"] == 1


def test_existing_alignment_blocks_the_event_even_with_constant_outputs(engine):
    x, y = quote("X"), quote("Y")
    data = tape()
    data["history"] = []
    data["events"] = data["events"][:3]
    rule = on(x).aligned(y).observe("constant", ticks(4)).observe("other", y.bid)
    first, _, last = replay(engine, rule.emit(full()), data)
    assert first["intent"] == "unavailable"
    assert list(first["outputs"].values()) == [["unavailable", "alignment", None]] * 2
    assert last["outputs"]["constant"] == ["emit", ["ticks", 4]]


def test_binding_order_includes_output_only_uses_before_buy():
    x = quote("X")
    rule = (
        on(x)
        .observe("op", choose(x.bid >= ticks(1), x.bid, half_edge(x.ask)))
        .emit(full(bid("buy", third(x.ask), lots(1))))
    )
    strategy = rule.wire()
    dag = dict(kind="evaluate", placement="local", source="day1@7", strategy=strategy)
    binding = dict(requested="local", data=dag["source"])
    plan = dict(kind="evaluate", placement="local", strategy=strategy)
    half, other = [operation.binding() for operation in used(strategy)]
    assert half["semantic"] == DATA["output_operation"] and other["semantic"][0] == "lab.third"
    assert _matches(dag, dict(plan, operations=[half, other]), binding)
    for wrong in ([other], [other, half], [half, half, other]):
        assert not _matches(dag, dict(plan, operations=wrong), binding)


def test_output_only_age_call_and_history_are_required_even_in_an_unselected_arm(engine):
    x = quote("X")
    width = minutes("X").closed(2).allow_previous(max_age_ms=62000).range_ticks()
    term = half_edge(width)
    rule = on(x).observe("age", choose(x.bid >= ticks(4), ticks(5), term)).emit(full())
    feature, _, location = WANT["feature"]
    features = dict(explain(rule)["required_features"])
    assert features[feature] == location
    assert features["operations@1"] == "/decision/outputs/0/2/3"
    assert features["strategy-bar-age@1"] == "/decision/outputs/0/2/3/2"
    assert len(used(rule.wire())) == 1 and history_for(rule.wire()) == 2
    data = tape()
    data["events"] = [data["events"][0], data["events"][5]]
    data["events"][1]["seq"] = 42
    initial, missing = replay(engine, rule, data)
    assert "bar_windows" not in initial and "calls" not in initial
    assert missing["outputs"]["age"][0] == "unavailable" and "calls" not in missing
    assert missing["bar_windows"][0]["count"] == 2 and missing["intent"] == "empty"


def test_no_cross_market_bars_and_no_partial_result_on_fault(engine):
    data = tape()
    data["events"][7]["market"] = "Y"
    with pytest.raises(Failure, match="unsupported_alignment"):
        replay(engine, aligned_outputs(), data)
    data = tape()
    data["events"] = data["events"][:1]
    overflow = ticks(2**63 - 1) - ticks(-1)
    p = on(quote("X")).observe("a", ticks(1)).observe("z", overflow).emit(full())
    with pytest.raises(Failure, match="overflow"):
        replay(engine, p, data)
    verify(replay(engine, aligned_outputs(), tape()))


@pytest.mark.parametrize("action", DATA["receipt_cases"]["actions"])
def test_pending_receipts_check_every_declaration_through_the_port_limit(action):
    def accepted(ports, ir=3, op="compose@1"):
        strategy = dict(ir=ir, decision=dict(op=op, updates=[], outputs=ports))
        return rows_match(dict(action=action, plan=dict(strategy=strategy)), {"rows": []})

    units = (("bool", True), ("ticks", -42), ("lots", 3))
    for offset in range(len(units)):
        entries = []
        for i in range(DATA["receipt_cases"]["too_many"]):
            kind, value = units[(i + offset) % len(units)]
            entries.append([f"v{i}", kind, [kind, value]])
        assert not accepted(entries)
        for n in range(1, len(entries)):
            ports = entries[:n]
            assert accepted(ports)
            for ir, op in [*DATA["receipt_cases"]["invalid_owners"], (3.0, "compose@1")]:
                assert not accepted(ports, ir, op)
            for i, (name, kind, term) in enumerate(ports):
                for invalid in (
                    {name: None, kind: None, "z": None}, [name, kind], [name, "unit", term],
                    ["buy", kind, term], ["z" * 81, kind, term], ["_bad", kind, term],
                ):
                    assert not accepted([*ports[:i], invalid, *ports[i + 1:]])
                if n > 1:
                    assert not accepted([*ports[:i], ports[(i + 1) % n], *ports[i + 1:]])


def test_pending_and_finished_histories_require_the_same_declarations(engine):
    rows = replay(engine, aligned_outputs(), tape())
    for prefix in ([], rows):
        verify_history(DATA["declaration"], prefix)
        for strategy in invalid_receipts():
            with pytest.raises(Failure, match=WANT["receipt"]["recovery"]):
                verify_history(strategy, prefix)


def test_prefix_requires_the_declared_set_and_types_once_per_judgment(engine):
    program = aligned_outputs()
    rows = replay(engine, program, tape())
    malformed = program.wire()
    # Iterating these object keys would reproduce the declared name and unit.
    malformed["decision"]["outputs"][0] = {"basis": None, "ticks": None, "z": None}
    with pytest.raises(Failure, match="recovery_required"):
        verify_history(malformed, rows)
    for wrong in (
        None, ["emit", ["lots", 7]], ["emit", ["ticks", True]], ["emit", 7],
        ["unavailable", "alignment", 0], ["unavailable", "closed.minute", True],
        ["unavailable", "unknown", None], ["emit", ["ticks", 1], 0],
    ):
        bad = deepcopy(rows)
        bad[2]["outputs"]["basis"] = wrong
        with pytest.raises(Failure, match="recovery_required"):
            verify_history(program.wire(), bad)
    for index in (1, 6, 7, 8, 14, 15, 16):
        bad = deepcopy(rows)
        bad[index]["outputs"] = bad[0]["outputs"]
        with pytest.raises(Failure, match="recovery_required"):
            verify_history(program.wire(), bad)
    for key in rows[0]["outputs"]:
        bad = deepcopy(rows)
        del bad[0]["outputs"][key]
        with pytest.raises(Failure, match="recovery_required"):
            verify_history(program.wire(), bad)


def test_equal_decisions_still_require_valid_output_declarations_on_both_sides(world):
    _, paper = world
    handle = paper.submit(aligned_outputs(), data=Recording(tape()))
    report = handle.compare(handle)
    assert report["first"]["decision"] is None
    original = handle.receipt
    empty = deepcopy(report)
    empty.update(status="prefix", aligned=0)
    for side in ("left", "right"):
        empty[side].update(rows=0, complete=False)
    expected = WANT["without_difference"]
    other = paper.submit(aligned_outputs(), data=Recording(tape(ready=True)))
    different = handle.compare(other)
    assert different["status"] == "different_input" and different["aligned"] == 0
    assert report["aligned"] == expected["complete"] and empty["aligned"] == expected["prefix"]
    for reply, right in ((report, original), (empty, original), (different, other.receipt)):
        check(reply, original, right)
        for declarations in DATA["invalid_declarations"]:
            for side in (0, 1):
                receipts = [original, right]
                malformed = deepcopy(receipts[side])
                malformed["plan"]["strategy"]["decision"]["outputs"] = declarations
                receipts[side] = malformed
                with pytest.raises(Failure, match=expected["invalid_declaration"]):
                    check(reply, *receipts)


def test_output_only_divergence_and_inconsistent_receipt(world):
    _, paper = world
    recording = Recording(tape())
    original = aligned_outputs()
    edited = original.wire()
    edited["decision"]["outputs"][0][2] = DATA["reverse"]
    left, right = (
        paper.submit(rule, data=recording) for rule in (original, Program.read(encode(edited)))
    )
    report = left.compare(right)
    first = report["first"]
    assert first["command"] is None and first["private"] is None
    item = first["decision"]
    assert item["row"] == WANT["compare"]["row"]
    malformed = deepcopy(left.receipt)
    malformed["plan"]["strategy"]["decision"]["outputs"][0] = {"basis": None, "ticks": None, "z": None}
    with pytest.raises(Failure, match="invalid_response"):
        check(report, malformed, right.receipt)
    for side in ("left", "right"):
        assert item[side]["outputs"]["basis"] == WANT["compare"][side]
        for value in (None, ["emit", ["lots", 3]], ["unavailable", "alignment", 0]):
            bad = deepcopy(report)
            bad["first"]["decision"][side]["outputs"]["basis"] = value
            with pytest.raises(Failure, match="invalid_response"):
                check(bad, left.receipt, right.receipt)
        bad = deepcopy(report)
        del bad["first"]["decision"][side]["outputs"]
        with pytest.raises(Failure, match="invalid_response"):
            check(bad, left.receipt, right.receipt)
