"""Expected independent outputs at each primary event, including held inputs."""

from copy import deepcopy
import json

from .bar_age_cases import candle
from .reaction_cases import event as notice
from .strategy_cases import FIXTURES, quote

CASE = json.loads((FIXTURES / "aligned_outputs.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def event(row):
    kind, *args = row
    if kind == "quote":
        market, seq, occurred, applied, bid, ask = args
        value = quote(market, seq, applied, bid, ask)
        value["at"][0] = occurred
        return value
    if kind == "bar":
        return dict(candle(*args), market="X", type=kind)
    return notice(row)


def tape(*, ready=False):
    rows = DATA["events"]
    if ready:
        rows = rows[:3] + DATA["candidate_after_3"]
    return dict(
        schema=1,
        config=dict(DATA["config"]),
        history=[candle(*b) for b in DATA["history"]],
        events=[event(row) for row in rows],
    )


def invalid_receipts():
    """Each change keeps the rest of the original declaration intact."""
    case = DATA["receipt_cases"]
    for ir, op in case["invalid_owners"]:
        strategy = deepcopy(DATA["declaration"])
        strategy["ir"] = ir
        strategy["decision"]["op"] = op
        yield strategy
    oversized = [[f"v{i}", "ticks", ["ticks", i]] for i in range(case["too_many"])]
    for declarations in [*DATA["invalid_declarations"], oversized]:
        strategy = deepcopy(DATA["declaration"])
        strategy["decision"]["outputs"] = declarations
        yield strategy


def invalid(name):
    raw = deepcopy(DATA["declaration"])
    d = raw["decision"]
    rows = d["outputs"]
    match name:
        case "duplicate":
            rows.append(rows[0])
        case "order":
            rows[0][0] = "buy"
        case "wrong_unit":
            rows[1][1] = "ticks"
        case "effect":
            rows[3][2] = ["empty"]
        case "state":
            rows[2][2] = ["previous", "other"]
        case "whole":
            d["alignment"] = "same_time"
        case "peer_bars":
            rows[-1][2][1] = ["read", "Y.minute"]
            raw["ports"].append(["Y.minute", "closed.minute", "bars"])
        case "role":
            raw["markets"][1] = "X"
        case "invalid_name":
            rows[1][0] = "-bad"
        case "empty":
            rows.clear()
        case "size":
            d["outputs"] = [[f"n{i}", "bool", ["bool", True]] for i in range(33)]
        case _:
            raise AssertionError(name)
    return raw


def observation(unit, value):
    if value == "alignment":
        return ["unavailable", value, None]
    if isinstance(value, list):
        return ["unavailable", *value]
    return ["emit", value if unit == "bool" else [unit, value]]


def expected_outputs(values):
    schema = DATA["declaration"]["decision"]["outputs"]
    return {
        name: observation(unit, value)
        for (name, unit, _), value in zip(schema, values, strict=True)
    }


def verify(rows):
    assert [row["intent"] for row in rows] == WANT["intent"]
    assert [row["reserved"] for row in rows] == WANT["reserved"]
    indexed = list(enumerate(rows, 1))
    held = [
        [i, r["reason"], r["missing"]]
        for i, r in indexed if r["intent"] == "unavailable"
    ]
    assert held == WANT["blocked"]
    assert [[i, r["command"]] for i, r in indexed if r["command"]] == WANT["commands"]
    expected = {i: expected_outputs(v) for i, *v in WANT["outputs"]}
    assert {i: r["outputs"] for i, r in indexed if "outputs" in r} == expected
    changes = {i: (version, calm, joined, seen) for i, version, calm, joined, seen in WANT["states"]}
    state = None
    for i, row in indexed:
        if i in changes:
            version, calm, joined, seen = changes[i]
            state = dict(version=version, values=dict(calm=calm, joined=joined, seen=seen))
        assert row["private"] == state, i
