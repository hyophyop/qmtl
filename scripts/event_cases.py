"""Reconstruct event-rule tapes from the independent recording fixtures."""

import json
from copy import deepcopy

from .strategy_cases import (
    DATA,
    DEFINITIONS,
    FIXTURES,
    REPLAY,
    bar_case,
    cross_case,
    quote,
    recording,
    registered,
    stamp,
)

CASE = json.loads((FIXTURES / "event_rules.json").read_bytes())
INPUT, WANT = CASE["input"], CASE["expected"]
FORMS = INPUT["forms"]
CHANGES = INPUT["edits"]
PRIMARY, REVERSE = DATA["cross"]["orders"]


def original(name):
    return registered() if name == "registered" else deepcopy(DEFINITIONS[name])


def tape(name, *, reverse=False):
    if name == "A":
        return bar_case()
    if name == "M":
        return cross_case(REVERSE if reverse else PRIMARY)
    assert name == "registered"
    events = []
    for kind, at, n, *values in INPUT["signal"]:
        if kind == "quote":
            events.append(quote("X", n, at, REPLAY["bid"], REPLAY["ask"]))
        else:
            ticks, end = values
            events.append(dict(type=kind, at=stamp(at), version=n, ticks=ticks, expires=end))
    return recording(events)


def review_tape():
    rec = tape("M")
    rec["events"] = rec["events"][: INPUT["review_through"]]
    return rec


def target_order():
    data = INPUT["target_order"]
    rec = bar_case()
    rec["events"] = [quote(*data["quote"]), *rec["events"][: data["through_bar"]]]
    rec["config"].update(inventory=data["inventory"], capacity=data["capacity"])
    return rec


def invalid(reason):
    declaration = registered()
    reg = declaration["decision"]["filter"]
    signal = declaration["ports"][-1]
    match reason:
        case "wrong_revision":
            reg["revision"] += 1
        case "unknown_atom":
            reg["ticks"] = ["wall_clock"]
        case "deep":
            reg["ticks"] = nested(INPUT["max_depth"] + 1)
        case "foreign_signal":
            signal[1] = "other.signal"
        case "signal_unit":
            signal[2] = "lots"
        case "missing_signal":
            declaration["ports"].pop()
        case "repeated_port":
            declaration["ports"].append(signal)
        case "outsized":
            reg["ticks"] = ["constant", 1 << 63]
        case "future":
            signal[1] = "label.signal"
        case "target_ticks":
            declaration = deepcopy(FORMS["A"])
            declaration["decision"]["output"] = ["read", "X.close"]
        case "full_in_partial" | "zero_ttl" | "unknown_trigger" | "inactive_sell":
            declaration = deepcopy(FORMS["M"])
            d = declaration["decision"]
            if reason == "zero_ttl":
                d["ttl_ms"] = 0
            elif reason == "unknown_trigger":
                declaration["triggers"].append("fill")
            elif reason == "inactive_sell":
                d["output"][3] = ["partial_bid", "sell", ["read", "X.ask"], ["lots", 1]]
            else:
                d["output"][3] = ["empty"]
        case _:
            raise AssertionError(reason)
    return declaration


def nested(depth):
    tree = ["signal"]
    for _ in range(depth):
        tree = ["add", ["constant", 0], tree]
    return tree


def observations(rows):
    return [r.get("target", r["intent"]) for r in rows]


def commands(rows):
    return [r["command"] for r in rows if r["command"]]


def verify(name, rows, *, edited):
    want = WANT[name]
    if name == "A":
        assert observations(rows) == want["otherwise" if edited else "base"]
        assert not commands(rows)
    elif name == "M":
        assert observations(rows) == want["base"]
        assert [r.get("edge") for r in rows] == [None, 1, 2, 1, None]
        assert commands(rows) == (want["improved_orders"] if edited else [["O8", "new", "X", 4, 1]])
        assert rows[2]["working"] == rows[3]["working"] == rows[4]["working"]
    else:
        assert name == "registered"
        assert observations(rows) == want["changed" if edited else "base"]
        assert [r.get("edge") for r in rows] == want["changed_edge" if edited else "edge"]
        assert commands(rows) == want["commands"]
        assert (
            next(i for i, row in enumerate(rows, 1) if row["command"])
            == want["command_rows"][int(edited)]
        )
