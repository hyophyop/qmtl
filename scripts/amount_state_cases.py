"""Adapt the independent reaction tape and inspect units without importing an SDK."""

import json
from copy import deepcopy

from . import reaction_cases as base
from .strategy_cases import FIXTURES

CASE = json.loads((FIXTURES / "amount_state.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def tape():
    prices = {seq: [bid, ask] for seq, bid, ask in DATA["quotes"]}
    events = deepcopy(base.INPUT["events"])
    for event in events:
        if event[0] == "quote" and event[2] in prices:
            event[3:] = prices[event[2]]
    return base.tape(events)


def declaration(variant="original"):
    raw = deepcopy(DATA["declaration"])
    changes = raw["decision"]["updates"]
    if variant in ("edit", "overflow"):
        changes[-1] = DATA[variant]
    elif variant == "unready":
        changes.insert(-1, DATA[variant])
        raw["ports"].append(["X.minute", "closed.minute", "bars"])
    else:
        assert variant == "original"
    return raw


def invalid(name):
    raw = declaration()
    entries = raw["decision"]["updates"]
    armed, clip, held, last, trail = entries
    match name:
        case "untyped":
            clip[1] = 1
        case "nonliteral":
            clip[1] = ["read", "X.inventory"]
        case "initial_overflow":
            last[1][1] = 2**63
        case "wrong_write":
            clip[2] = ["ticks", 1]
        case "wrong_read":
            held[2] = ["previous", "last", "lots"]
        case "bare_read":
            armed[2] = ["previous", "last"]
        case "foreign":
            trail[2][1] = "other"
        case "duplicate":
            entries.append(last)
        case "inactive":
            held[2] = ["choose", ["bool", True], held[2], ["previous", "last", "lots"]]
        case "cycle":
            clip[2] = ["next", "clip"]
        case _:
            raise AssertionError(name)
    return raw


def state(fields):
    version, armed, clip, held, last, trail, *missing = fields
    values = dict(
        armed=armed,
        clip=["lots", clip],
        held=["lots", held],
        last=["ticks", last],
        trail=["ticks", trail],
    )
    if missing:
        values["spread"] = ["ticks", missing[0]]
    return dict(version=version, values=values)


def verify(rows, *, edited=False):
    assert [row["intent"] for row in rows] == WANT["intent"]
    for index, row in enumerate(rows):
        fields = list(WANT["states"][index])
        if edited:
            fields[-1] = WANT["edited_trail"][index]
        assert row["private"] == state(fields), (index, row["private"])
    commands = [[n, row["command"]] for n, row in enumerate(rows, 1) if row.get("command")]
    assert commands == WANT["commands"]
