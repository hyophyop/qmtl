"""Bind SDK inputs by name, then exercise the public validator and ledger."""

import json
from pathlib import Path

import pytest
from qmtl import Failure, Program, Ticks, inventory, lots, minutes, op, quote, ticks
from qmtl_runtime.transport import encode

from examples.python.composition import named, rules
from examples.python.operations import half_edge

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "named_inputs.json").read_text())
DATA, WANT = CASE["input"], CASE["expected"]
BASE = json.loads((ROOT / "composition.json").read_text())["input"]["strategy"]


def inputs():
    q = quote("X")
    return {"X.ask": q.ask, "X.bid": q.bid, "X.inventory": inventory("X"), "X.minute": minutes("X")}


def build(named_values, tag, pairs, params, *, reorder=False):
    def value(term):
        if isinstance(term, str):
            return named_values[term]
        return {"ticks": ticks, "lots": lots}[term[0]](term[1])

    args = [(k, value(x)) for k, x in pairs]
    return op(tag, tuple(reversed(args)) if reorder else args, params)


@pytest.mark.parametrize("reorder", [False, True])
def test_same_guard_for_each_enumeration_and_shorthand(reorder):
    terms = inputs()
    for key, tag, pairs, params in DATA["bindings"]:
        terms[key] = build(terms, tag, pairs, params, reorder=reorder)
    assert terms["ok"].wire() == BASE["decision"]["output"][1]
    assert named().wire() == BASE
    assert Program.read(encode(BASE)) == named()
    assert rules()[0].window(30) == named()


@pytest.mark.parametrize("example,want", list(zip(DATA["invalid"], WANT["invalid"], strict=True)))
def test_first_refusal_and_original_bindings(example, want):
    before = encode(example)
    with pytest.raises(Failure) as err:
        build(inputs(), *example)
    assert [err.value.code, err.value.context["port"]] == want
    assert err.value.stage == "strategy"
    assert encode(example) == before


@pytest.mark.parametrize("bad", [None, "ab", {"x"}, ["ab"], [[1, None]], [["lhs"]], ["lhs", "rhs"]])
def test_reject_malformed_bindings(bad):
    with pytest.raises(Failure, match="invalid_port"):
        op("add@1", bad, {})
    with pytest.raises(Failure, match="invalid_port"):
        op("add@1", {"lhs": lots(1), "rhs": lots(2)}, bad)


def test_units_repeated_inputs_and_nested_operation():
    q = quote("X")
    same = {"lhs": q.ask, "rhs": q.ask}
    assert op("subtractTicks@1", same, {}) == q.ask - q.ask
    assert op("add@1", same, {}) == q.ask + q.ask
    assert op("ge@1", {"lhs": lots(1), "rhs": lots(2)}, {}) == (lots(1) >= lots(2))
    delta = op("subtractTicks@1", dict(same, lhs=q.bid), {})
    assert op(half_edge, {"delta": delta}, {}) == half_edge(q.bid - q.ask)
    assert op(half_edge, {"delta": Ticks(-1)}, {}) == Ticks(-1)
    with pytest.raises(Failure, match="invalid_port"):
        op(half_edge, {"delta": delta}, {"count": 1})
    for count in (1, 512):
        bars = minutes("X")
        assert (
            op("rangeTicks@1", {"bars": bars}, {"count": count}) == bars.closed(count).range_ticks()
        )


def test_unknown_revision_refused_on_read():
    original = encode(BASE).replace(b"subtractTicks@1", b"subtractTicks@2")
    with pytest.raises(Failure, match="unsupported_operation") as err:
        Program.read(original)
    assert err.value.context == {"port": "subtractTicks@2"}
    assert b"subtractTicks@2" in original


def test_named_inputs_recover_existing_requests_and_first_change(world):
    _, client = world
    key = "named"
    run = client.submit(named(), request_id=key)
    assert client.submit(Program.read(encode(BASE)), request_id=key).receipt == run.receipt

    def signals(r):
        return [row["intent"] for row in r.result()["rows"]]

    reference = signals(run)
    assert reference == WANT["signals"]
    for case, program, count in (("reversed", named(reverse=True), 30), ("long", named(60), 60)):
        with pytest.raises(Failure, match="request_conflict"):
            client.submit(program, request_id=key)
        plan = client.explain(program)
        assert plan.details["history"] == count
        changed = plan.submit()
        assert changed.receipt["graph"] != run.receipt["graph"]
        observed = signals(changed)
        assert observed == WANT[case]
        first = next(
            i for i, (x, y) in enumerate(zip(reference, observed, strict=True), 1) if x != y
        )
        assert first == WANT["first_change"][case]
    assert signals(client.submit(named(), data="gap")) == WANT["gap"]
    assert signals(client.submit(rules()[2])) == WANT["confirmed"]
    assert client.lookup(key).receipt == run.receipt
