"""Check discovery, plan stability and summary values without either SDK or Gateway."""

import json
from pathlib import Path

ROOT = Path("contracts/fixtures")
DOC = json.loads((ROOT / "world_submission.json").read_text())
DATA, WANT = DOC["input"], DOC["expected"]


def test_visibility_precedes_default_and_name_selection():
    for (subject, key), want in zip(DATA["resolve"], WANT["resolve"], strict=True):
        refs = [
            f"{name}@{revision}"
            for name, revision, allowed, default in DATA["catalog"]
            if subject in allowed and (default if key is None else key in (name, f"{name}@{revision}"))
        ]
        if len(refs) == 1:
            assert want == refs
        elif refs:
            assert want == ["ambiguous_data", *refs]
        else:
            assert want == ["missing_data"]


def test_day1_interval_and_first_decision_are_independent_of_execution():
    author = json.loads((ROOT / DATA["source"]).read_text())
    tape, base = author["input"], author["expected"]
    rows, first = tape["quotes"], WANT["first"]
    assert first["interval_ms"] == [rows[0][1], rows[-1][1]]
    assert first["rows"] == len(rows) == first["duplicates"] + first["decisions"]
    assert len({row[0] for row in rows}) == first["decisions"]
    assert first["width_ticks"] == base["width_ticks"]["base"] > tape["base"]["maximum_ticks"]
    assert first["intent"] == base["base"][0]
    assert first["requested"] == tape["defaults"]["placement"]
    assert first["action"] == tape["defaults"]["action"]
    assert first["data"] == tape["base"]["data"]
    assert WANT["gap"]["seq"] == first["seq"] == rows[0][0]
    assert WANT["gap"]["missing_end_ms"] == base["missing"]["end_ms"]
    assert first["commands"] == WANT["gap"]["commands"] == 0
    assert first["live"] is False and first["measured_pnl"] is None


def test_preconditions_and_reference_before_submission():
    for change, outcome in zip(DATA["changes"], WANT["confirmed"], strict=True):
        if change == "none":
            assert outcome == "accepted"
        elif change == "revoked":
            assert outcome == "read_revoked"
        else:
            assert outcome == "recheck_required"
    for inputs, result in zip(DATA["submissions"], WANT["submissions"], strict=True):
        explicit, durable, response = inputs
        status, calls, resends = result
        assert calls == int(durable) and resends == 0
        if not durable:
            assert status == ("reference_unavailable" if explicit else "request_id_required")
        else:
            assert status == ("outcome_unknown" if response == "lost" else "accepted")
    assert WANT["wait"] == ["timeout" if t == 0 else state for state, t in DATA["wait"]]
