"""Expected observations are supplied by the independent call-sharing contract."""

import json

from .sdk_conformance import FIXTURES

CASE = json.loads((FIXTURES / "call_sharing.json").read_bytes())
INPUT, WANT = CASE["input"], CASE["expected"]


def tape():
    rows = json.loads((FIXTURES / "strategy_authoring.json").read_bytes())["input"]["quotes"]
    return dict(
        schema=1,
        history=[],
        events=[
            dict(type="quote", market="X", session="day", seq=n, at=[t] * 3, bid=b, ask=a)
            for n, t, b, a in rows
        ],
        config=dict(cut=0, inventory=1, capacity=4, first_order=8, max_age=100, policy_end=10000),
    )


def declaration(shared=True):
    name, initial = INPUT["slot"]

    def test():
        return ["ge@1", ["op", INPUT["operation"], INPUT["argument"]], ["ticks", INPUT["minimum"]]]

    decision = dict(
        op="compose@1",
        slot="buy",
        updates=[[name, initial, test()]],
        output=[
            "choose",
            ["and@1", ["previous", name], test()],
            ["bid", "buy", ["read", INPUT["price"]], ["lots", INPUT["size"]]],
            ["empty"],
        ],
    )
    if shared:
        decision["share_calls"] = INPUT["sharing"]
    return dict(
        ir=3,
        markets=["X"],
        triggers=["quote"],
        ports=[["X.ask", "quote.ask", "ticks"], ["X.bid", "quote.bid", "ticks"]],
        decision=decision,
    )


def without_calls(rows):
    return [{k: v for k, v in row.items() if k != "calls"} for row in rows]


def verify(rows, mode="shared", *, journal=True):
    assert [r["intent"] for r in rows] == WANT["intent"]
    assert [r["private"]["version"] for r in rows] == WANT["version"]
    assert [r["private"]["values"]["previous"] for r in rows] == WANT["previous"]
    assert [[i, r["command"]] for i, r in enumerate(rows, 1) if r["command"]] == WANT["commands"]
    keys = []
    for i, (r, count) in enumerate(zip(rows, WANT[mode], strict=True)):
        calls = r.get("calls", [])
        assert len(calls) == count
        for call in calls:
            assert call["operation"] == INPUT["operation"]
            assert call["arguments"] == [WANT["input"][i]]
            assert call["result"] == WANT["result"][i]
            if journal:
                keys.append(call["key"])
    assert len(set(keys)) == len(keys)
    return keys
