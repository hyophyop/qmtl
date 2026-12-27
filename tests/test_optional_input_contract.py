"""Compute the two handler inputs from earlier D3 observations, without an SDK."""

import json
from pathlib import Path


def read(name):
    return json.loads((Path("contracts/fixtures") / name).read_bytes())


EXAMPLE = read("optional_input.json")
DATA, WANT = EXAMPLE["input"], EXAMPLE["expected"]
BASE = read(DATA["recording"])
TAPE, BARS = BASE["input"], BASE["expected"]


def first(a, b):
    return next((i for i, pair in enumerate(zip(a, b, strict=True), 1) if pair[0] != pair[1]), None)


def test_one_transition_per_quote_or_explicit_absence():
    assert DATA["initial"] == TAPE["slot"]
    assert DATA["inputs"] == [
        ["le@1", BARS["term"], ["ticks", TAPE["threshold"]]],
        ["read", "X.bid"],
    ]
    ticks, lots = TAPE["buy"]
    _, previous = DATA["initial"]
    calls, required, decisions, versions, states = [], [], [], [], []
    for n, (old, observation) in enumerate(zip(BARS["intent"], BARS["outcomes"], strict=True), 1):
        if observation is None:
            assert old in ("duplicate", "no_trigger", "unconfirmed")
            decisions.append(old)
        else:
            status, _, _, _, width, absent = observation
            if status == "ready":
                eligible = width <= TAPE["threshold"]
                value = ["ready", eligible]
                required.append(n)
            else:
                assert status == "expired" and width is None
                eligible = False
                value = ["missing", "closed.minute", absent]
            intent = ["bid", "buy", ticks, lots] if previous and eligible else ["empty"]
            calls.append([n, [previous, value, ticks], [eligible, intent]])
            previous = eligible
            decisions.append(intent[0])
        versions.append(len(calls))
        states.append(previous)
    assert required == WANT["required_calls"] and calls == WANT["calls"]
    assert (
        decisions == WANT["intent"] and versions == WANT["version"] and states == WANT["previous"]
    )


def test_first_cancellation_request_is_distinct_from_a_later_confirmation():
    # One working order. A request to cancel it stays pending through the last quote.
    issued = []
    for n, intent in enumerate(WANT["intent"], 1):
        if not issued and intent == "bid":
            issued.append([n, ["O8", "new", "X", *TAPE["buy"]]])
        elif len(issued) == 1 and intent == "empty":
            issued.append([n, ["C9", "cancel", "O8"]])
    assert issued == WANT["commands"]
    count = len(TAPE["events"])

    def effects(data):
        return [dict(data["commands"]).get(i) for i in range(1, count + 1)]

    assert WANT["first"] == [
        "complete",
        count,
        first(BARS["intent"], WANT["intent"]),
        first(BARS["version"], WANT["version"]),
        first(effects(BARS), effects(WANT)),
        None,
    ]
    assert not any(e[0] in {"fill", "cancel_final"} for e in TAPE["events"])


def test_verification_cases_cover_present_false_and_missing_separately():
    for status, at in DATA["other_missing"]:
        assert BARS["none" if status == "no_close" else status][-1] == at
    choices = set()
    for (previous, argument, price), (later, output) in WANT["registered"]:
        choices.add((previous, tuple(argument)))
        ready = argument == ["ready", True]
        assert later is ready
        assert output == (
            ["bid", "buy", price, DATA["observed"][-1]] if previous and ready else ["empty"]
        )
    assert len(choices) == 6
    denied = {json.dumps(v) for v in DATA["invalid"]}
    assert all(json.dumps(arg[1]) not in denied for _, arg, _ in WANT["calls"])
