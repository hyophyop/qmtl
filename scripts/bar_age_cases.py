"""Build the public recording and compare its observations with the D3 fixture."""

import json

from scripts.strategy_cases import FIXTURES, quote, recording

CASE = json.loads((FIXTURES / "bar_age.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def candle(end, received, applied, revision, final, high, low, last):
    return dict(at=[end, received, applied], revision=revision, final=final, hlc=[high, low, last])


def event(record):
    kind, *parts = record
    if kind == "bar":
        return dict(candle(*parts), market=DATA["market"], type=kind)
    seq, received, applied = parts
    row = quote(DATA["market"], seq, received, DATA["buy"][0], 7)
    row["at"][2] = applied
    return row


def tape():
    data = recording([event(r) for r in DATA["events"]], history=False)
    data["config"].update(cut=DATA["cut"])
    data["history"] = [candle(*b) for b in DATA["history"]]
    return data


def declaration(*, strict=False, count=None):
    term = list(WANT["term"])
    if count is not None:
        term[2] = count
    if strict:
        term = ["rangeTicks@1", *term[1:3]]
    ok = ["le@1", term, ["ticks", DATA["threshold"]]]
    name, initial = DATA["slot"]
    return dict(
        ir=3,
        markets=[DATA["market"]],
        ports=[["X.bid", "quote.bid", "ticks"], ["X.minute", "closed.minute", "bars"]],
        triggers=["quote"],
        decision=dict(
            op="compose@1",
            slot="buy",
            updates=[[name, initial, ok]],
            output=[
                "choose",
                ["and@1", ["previous", name], ok],
                ["bid", "buy", ["read", "X.bid"], ["lots", DATA["buy"][1]]],
                ["empty"],
            ],
        ),
    )


def invalid():
    for value in DATA["invalid"]:
        raw = declaration()
        raw["decision"]["updates"][0][2][1][3] = value
        yield raw, WANT["invalid"]
    raw = declaration()
    raw["decision"]["updates"][0][2][1].pop()
    yield raw, WANT["absent"]


def evidence(row):
    (window,) = row["bar_windows"]
    status, end, revision, age, width, missing = (
        window[k] for k in ("status", "end_ms", "revision", "age_ms", "width", "missing_ms")
    )
    assert window["count"] == DATA["count"] and window["max_age_ms"] == DATA["max_age_ms"]
    assert window["required_ms"] == 60_000
    return [status, end, revision, age, width, missing]


def verify(rows, variant=""):
    assert [r["intent"] for r in rows] == WANT[variant or "intent"]
    assert [r["private"]["version"] for r in rows] == WANT[
        variant + "_version" if variant else "version"
    ]
    commands = [[i, r["command"]] for i, r in enumerate(rows, 1) if r["command"]]
    assert commands == WANT["strict_commands" if variant else "commands"]
    if variant == "strict":
        assert not any("bar_windows" in r for r in rows)
    if not variant:
        assert [r["private"]["values"]["previous"] for r in rows] == WANT["previous"]
        assert [evidence(r) if "bar_windows" in r else None for r in rows] == WANT["outcomes"]
