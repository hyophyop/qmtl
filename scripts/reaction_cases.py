"""Inputs and observations for the independent quote/fill/expiry case."""

import json
from copy import deepcopy

from scripts.strategy_cases import FIXTURES, quote, recording, stamp

CASE = json.loads((FIXTURES / "reactions.json").read_bytes())
INPUT, WANT = CASE["input"], CASE["expected"]


def declaration():
    return deepcopy(INPUT["declaration"])


def event(source):
    kind, t, *args = source
    value = dict(type=kind, at=stamp(t))
    match kind:
        case "quote":
            seq, bid, ask = args
            return quote("X", seq, t, bid, ask)
        case "fill":
            order, ident, lots = args
            return dict(value, market="X", order=order, id=ident, lots=lots, conditional=False)
        case "timer":
            return dict(value, id=args[0])
        case "cancel_final":
            return dict(value, id=args[0], cumulative=args[1])
        case "advance":
            return value
        case _:
            raise ValueError(kind)


def tape(events=None):
    rows = INPUT["events"] if events is None else events
    data = recording([event(e) for e in rows], history=False)
    data["config"].update(cut=0, **{k: INPUT[k] for k in ("inventory", "capacity", "first_order")})
    return data


def observation(row):
    private = row["private"]
    values = private["values"]
    return [
        row["intent"],
        private["version"],
        values["armed"],
        values["cold"],
        values["filled"],
        row["inventory"],
        row["reserved"],
        row["command"],
    ]


def invalid(reason):
    raw = declaration()
    d = raw["decision"]
    match reason:
        case "without_fill" | "fill_in_dead_branch":
            raw["triggers"].remove("fill")
            if reason == "fill_in_dead_branch":
                d["updates"] = []
                d.pop("reset_on_expiry")
                d["output"] = [
                    "choose",
                    ["bool", True],
                    ["empty"],
                    ["choose", ["is_fill"], ["empty"], ["empty"]],
                ]
                raw["ports"] = []
        case "without_expiry":
            raw["triggers"].remove("timer")
            d.pop("expiry")
            d.pop("ttl_ms")
        case "unknown_state":
            d["reset_on_expiry"].append("other")
        case "double_reset":
            d["reset_on_expiry"].append("cold")
        case "empty_reset":
            d["reset_on_expiry"] = []
        case "wrong_unit":
            d["output"][2][3][2] = ["add@1", ["ticks", 1], ["lots", 2]]
        case "unselected_sell":
            d["output"][2][3][1] = "sell"
        case _:
            raise ValueError(reason)
    return raw


def verify(rows):
    assert [observation(row) for row in rows] == WANT["rows"]
    assert not any(row.get("calls") for row in rows)


def swapped():
    events = INPUT["events"]
    same_time = [events[i - 1] for i in INPUT["same_time_order"]]
    return tape([*events[:6], *same_time, *events[9:]])


def late():
    events = INPUT["events"]
    return tape([*events[:6], ["quote", INPUT["late_next_quote_ms"], *events[8][2:]]])
