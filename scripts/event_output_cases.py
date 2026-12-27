"""Assemble transport inputs and compare public outcomes to independent event cases."""

import json
from copy import deepcopy

from .event_cases import FORMS, commands, observations, original, tape, target_order
from .strategy_cases import FIXTURES, quote

CASE = json.loads((FIXTURES / "event_outputs.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def ports(keys):
    return [[name, "quote." + name.split(".")[1], "ticks"] for name in keys]


def source(kind):
    if kind == "target":
        return deepcopy(FORMS[DATA[kind]["form"]])
    assert kind == "pair"
    rule = DATA[kind]
    return dict(
        ir=3,
        markets=rule["markets"].copy(),
        triggers=["quote"],
        ports=ports(WANT[kind]["original_ports"]),
        decision=dict(
            op="on_either@1", slot="buy", ttl_ms=rule["ttl_ms"], output=deepcopy(rule["prior"])
        ),
    )


def expected(kind, *, boundary=False):
    raw = source(kind)
    old = raw["decision"]["output"]
    raw["decision"]["output"] = [*WANT[kind]["rule"][:-1], old]
    if kind == "pair":
        raw["decision"]["ttl_ms"] = DATA[kind]["boundary_ms" if boundary else "replace_ttl_ms"]
        raw["ports"] = ports(WANT[kind]["ports"])
    return raw


def renamed(raw):
    """Give the primary the lexically last name, preserving the role of each read."""
    return rebound(raw, DATA["rename"])


def rebound(raw, markets):
    """Relabel these fixture declarations in a single pass, including swaps."""
    names = dict(zip(raw["markets"], markets, strict=True))

    def change(value):
        if isinstance(value, dict):
            return {k: change(v) for k, v in value.items()}
        if isinstance(value, list):
            return [change(v) for v in value]
        if isinstance(value, str):
            market, dot, field = value.partition(".")
            if market in names:
                return names[market] + dot + field
        return value

    result = change(raw)
    result["ports"].sort()
    return result


def recording(kind, *, reverse=False):
    if kind == "target":
        data = target_order()
        for bar in data["events"][1:]:
            if bar["revision"] == 1:
                bar["hlc"] = [DATA[kind]["first_close"]] * 3
        return data
    assert kind == "pair"
    data = tape("M", reverse=reverse)
    data["events"][0]["bid"] = DATA[kind]["initial_bid"]
    data["events"][-1:] = [quote(*entry) for entry in DATA[kind]["tail"]]
    return data


def invalid(name):
    """Wrong-family edits go through the accessor. Malformed wires go through import."""
    if "_as_" in name:
        kind, requested = name.split("_as_")
        return "keep_" + requested, original("B") if kind == "managed" else source(kind)
    raw = source(
        "target" if name in ("no_close", "foreign_bar", "negative", "ticks_in_target") else "pair"
    )
    d = raw["decision"]
    match name:
        case "foreign_bar":
            d["output"][1][1] = ["read", "Z.close"]
        case "foreign_quote":
            d["output"][1][1][1] = ["read", "Z.ask"]
        case "no_close":
            d["output"] = ["lots", 0]
        case "no_peer":
            d["output"] = d["output"][2]
        case "negative":
            d["output"][2] = ["lots", -1]
        case "zero_ttl":
            d["ttl_ms"] = 0
        case "full_in_partial":
            d["output"] = ["empty"]
        case "ticks_in_target":
            d["output"] = ["read", "X.close"]
        case _:
            raise AssertionError(name)
    return "read", raw


def verify(kind, rows, case):
    want = WANT[kind]
    assert observations(rows) == want[case], (case, observations(rows))
    if case == "bar":
        assert not commands(rows)
        return
    key = case + "_commands" if case in ("boundary", "reordered") else "commands"
    selected = [[i, r["command"]] for i, r in enumerate(rows, 1) if r["command"]]
    assert selected == want[key], (case, selected)
    if kind == "target":
        assert rows[-1]["reserved"] == want["reserved_after_cancel"]
    else:
        sent = selected[0][0]
        working = rows[sent - 1]["working"]
        assert working and all(rows[i - 1]["working"] == working for i in want["held_rows"])
