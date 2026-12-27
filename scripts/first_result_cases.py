"""Oracles shared by installed applications and service-level tests."""

import json

from . import (
    bar_age_cases as bars,
)
from . import (
    event_cases as events,
)
from . import (
    optional_input_cases as optional,
)
from . import (
    reaction_cases as reactions,
)
from .strategy_cases import FIXTURES

SPEC = json.loads((FIXTURES / "first_result.json").read_bytes())
DATA, WANT = SPEC["input"], SPEC["expected"]


def recordings():
    for name, (source, key, *length) in DATA.items():
        if source == "event_rules":
            tape = events.tape(key)
            if length:
                tape["events"] = tape["events"][: length[0]]
            yield name, events.original(key), tape
        elif source == "reactions":
            yield (
                name,
                reactions.declaration(),
                reactions.late() if name == "late" else reactions.tape(),
            )
        elif source in {"bar_age", "optional_input"}:
            tape = optional.absence(key) if name == "absent" else bars.tape()
            kind = "required" if name == "required" else "observed"
            yield name, optional.declaration(kind), tape


def verify(name, report, progress):
    first = report["first_decision"]
    missing = report["first_input_hold"]
    blocked = report["first_command_hold"]
    projected = dict(report)
    projected["decision"] = projected["input"] = projected["command"] = None
    rows = progress.get("rows", [])
    if first is not None:
        row = rows[first["row"] - 1]
        event = first["event"]
        assert event["at"] == row["event"]["at"] and first["automatic"] is row["automatic"]
        assert first["intent"] == row["intent"] and row["judged"]
        projected["decision"] = [
            first["row"],
            event["type"],
            event.get("market"),
            event.get("seq"),
            first["intent"],
        ]
    if missing is not None:
        projected["input"] = [missing["row"], missing["reason"], missing["missing_end_ms"]]
        if missing["row"] is not None:
            row = rows[missing["row"] - 1]
            assert row["intent"] == "unavailable" and row["reason"] == missing["reason"]
    if blocked is not None:
        row = rows[blocked["row"] - 1]
        assert row["intent"] != "unavailable" and row["blocked"] == blocked["reason"]
        projected["command"] = [blocked["row"], blocked["reason"]]
        if not progress.get("next"):
            assert "reconcile" in report["next"] and "submit" not in report["next"]
            assert ("missing" in report["next"]) is (missing is not None)
    if progress.get("next"):
        assert report["next"] == progress["next"]
    actual = [projected[k] for k in WANT["columns"]]
    assert actual == WANT["cases"][name], (name, actual)
    if name == "closed":
        assert first == WANT["closed"] and report["first_valid"] is None
    if name == "late":
        (auto,) = [(i, r) for i, r in enumerate(rows, 1) if r["automatic"]]
        i, r = auto
        assert [i, r["event"]["type"], r["event"]["at"][2], r["intent"]] == WANT["automatic"]
    assert report["live"] is False and report["measured_pnl"] is None
