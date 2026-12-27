"""Inputs and expected public declarations for edits of the confirmed bar example."""

import json

from . import bar_age_cases as base
from .strategy_cases import FIXTURES, quote

CASE = json.loads((FIXTURES / "state_edit.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
VARIANTS = ("add_only", "replace_only", "edited")


def tape():
    result = base.tape()
    for seq, at in DATA["more"]:
        result["events"].append(quote("X", seq, at, base.DATA["buy"][0], DATA["ask"]))
    for event in result["events"]:
        if event["type"] == "quote" and event["seq"] in DATA["narrow"]:
            event["ask"] = DATA["narrow_ask"]
    return result


def declaration(stage="edited"):
    program = base.declaration()
    d = program["decision"]
    (prev,) = d["updates"]
    name, _, old = prev
    if stage in ("replace_only", "edited"):
        program["ports"].insert(0, ["X.ask", "quote.ask", "ticks"])
        spread = ["subtractTicks@1", ["read", "X.ask"], ["read", "X.bid"]]
        prev[2] = ["and@1", old, ["ge@1", spread, ["ticks", DATA["min_spread"]]]]
    if stage in ("add_only", "edited"):
        armed, initial = DATA["new_slot"]
        d["updates"].insert(0, [armed, initial, ["and@1", ["previous", name], old]])
    if stage == "edited":
        d["output"] = ["choose", ["previous", armed], d["output"], ["empty"]]
    return program


def verify(rows, stage="edited"):
    decisions = [row["intent"] for row in rows]
    assert decisions == WANT["original" if stage == "add_only" else stage]
    assert [row["private"]["version"] for row in rows] == WANT["version"]
    if stage != "original":
        pairs = zip(decisions, WANT["original"], strict=True)
        first = next((i for i, (a, b) in enumerate(pairs, 1) if a != b), None)
        assert first == WANT["first_change"][stage]
    if stage == "edited":
        assert [row["private"]["values"] for row in rows] == [
            dict(previous=p, armed=a) for p, a in zip(WANT["previous"], WANT["armed"], strict=True)
        ]
    commands = [[i, r["command"]] for i, r in enumerate(rows, 1) if r["command"]]
    assert commands == WANT["commands" if stage == "edited" else "original_commands"]
