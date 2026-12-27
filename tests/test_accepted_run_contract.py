"""Derive stale-handle results from a separate run directory and read permission."""

import json
from pathlib import Path

FIXTURES = Path("contracts/fixtures")
SPEC = json.loads((FIXTURES / "accepted_run.json").read_bytes())
DATA, EXPECTED = SPEC["input"], SPEC["expected"]


def test_two_acceptances_can_share_the_same_request_and_plan():
    original = json.loads((FIXTURES / "strategy_authoring.json").read_bytes())["input"]
    assert DATA["same"]["id"] == original["recovery"]["id"]
    assert DATA["same"]["data"] == original["base"]["data"]
    assert DATA["handle"] == original["recovery"]["run"] != DATA["restored"]["run"]
    assert DATA["reads"] == ["status", "result", "trace", "wait"]


def test_grant_then_selection_then_reply():
    def simulate(grant, run, delivery):
        stage = DATA["restored"]["stage"] if run else None
        if grant == "revoked":
            return ["read_revoked", "read_revoked", stage]
        if DATA["handle"] != run:
            return ["not_found", "not_found", stage]
        answer = "outcome_unknown" if delivery == "missing" else "reconciled"
        return [stage, answer, "reconciled"]

    assert {name: simulate(*row) for name, row in DATA["steps"].items()} == EXPECTED["steps"]
    assert EXPECTED["recovery"] == {"request_id": DATA["same"]["id"]}


def test_explicit_action_only():
    assert not any(EXPECTED["stale_effects"].values())
    assert EXPECTED["manual_resumes"] == 1
    assert EXPECTED["automatic_retries"] == EXPECTED["live_grants"] == 0
