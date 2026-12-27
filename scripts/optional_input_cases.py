"""Cross-check the observed handler with the required baseline on the same recording."""

import json
from copy import deepcopy

from scripts import bar_age_cases as bars
from scripts.strategy_cases import FIXTURES

CASE = json.loads((FIXTURES / "optional_input.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def declaration(kind="observed"):
    raw = bars.declaration()
    raw["decision"] = dict(
        op="handle@1", slot="buy", handler=DATA[kind], state=DATA["initial"], inputs=DATA["inputs"]
    )
    return deepcopy(raw)


def verify(rows, kind="observed"):
    if kind == "required":
        bars.verify(rows)
        assert [i for i, r in enumerate(rows, 1) if r.get("calls")] == WANT["required_calls"]
    else:
        assert [r["intent"] for r in rows] == WANT["intent"]
        assert [r["private"]["values"]["previous"] for r in rows] == WANT["previous"]
        assert [r["private"]["version"] for r in rows] == WANT["version"]
        assert [[i, r["command"]] for i, r in enumerate(rows, 1) if r["command"]] == WANT[
            "commands"
        ]
        assert [bars.evidence(r) if "bar_windows" in r else None for r in rows] == bars.WANT[
            "outcomes"
        ]
        assert [
            [i, c["arguments"], c["result"]]
            for i, r in enumerate(rows, 1)
            for c in r.get("calls", [])
        ] == WANT["calls"]
    assert all(c["operation"] == DATA[kind] for r in rows for c in r.get("calls", []))


def absence(kind):
    data = bars.tape()
    data["history"] = [
        bar for bar in data["history"] if kind == "gap" and bar["at"][0] != bars.DATA["gap_end"]
    ]
    return data
