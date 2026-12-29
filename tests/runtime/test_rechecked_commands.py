"""Check every admissible and refused prefix, including the actual restart reply."""

import json
from pathlib import Path

import pytest
from qmtl.run_progress import consistent, evidence_matches

from scripts.rechecked_command_cases import observation

SPEC = json.loads(Path("contracts/fixtures/rechecked_commands.json").read_bytes())
DATA, WANT = SPEC["input"], SPEC["expected"]


def source():
    rows = [{"command": None} for _ in range(10)]
    for index, command in zip((2, 4, 8), DATA["orders"], strict=True):
        rows[index - 1]["command"] = command
    return dict(rows=rows, proof="p7", decision={})


@pytest.mark.parametrize("name", DATA["cases"])
def test_recheck_never_grants_new_permission_or_hides_previous_orders(name):
    p = observation(source(), DATA, name)
    counts = dict(commands=len(p["orders"]), rows=len(p["rows"]), hypothetical=0)
    assert consistent("campaign", p)
    assert p["allowed"] is WANT["new_permission"]
    assert p["complete"] is WANT["complete"]
    assert evidence_matches("campaign", p, counts) is (name in WANT["retain"])


@pytest.mark.parametrize("field", ["posted", "trace", "proof"])
def test_missing_prior_evidence_cannot_justify_a_premature_order(field):
    p = observation(source(), DATA, "first")
    del p[field]
    assert not evidence_matches("campaign", p, dict(commands=1, rows=10, hypothetical=0))


@pytest.mark.parametrize(
    "stage,goal",
    [
        ("committed", "record"),
        ("propagated", "record"),
        ("reconciled", "record"),
        ("committed", "stop"),
        ("reconciled", "stop"),
    ],
)
def test_reported_journal_survives_a_change_in_authority(stage, goal):
    case = "applied" if stage == "propagated" else "first"
    p = observation(source(), DATA, case)
    p["stage"] = p["decision"]["phase"] = stage
    stopping = goal == "stop"
    active = stage == "reconciled" and not stopping
    p["decision"].update(goal=goal, active=active, reason="withdrawn" if stopping else None)
    p.update(
        state="withdrawn" if stopping else stage,
        allowed=active,
        complete=stopping and stage == "reconciled",
    )
    assert consistent("campaign", p)
    counts = dict(commands=len(p["orders"]), rows=len(p["rows"]), hypothetical=0)
    assert evidence_matches("campaign", p, counts)
    p["orders"].clear()
    counts["commands"] = 0
    assert not evidence_matches("campaign", p, counts)
    p["posted"] = p["posted"][:1]
    assert evidence_matches("campaign", p, counts)
