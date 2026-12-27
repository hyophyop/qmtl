"""Recompute denominators even if a response never completed."""

from __future__ import annotations

import gzip
import json

import pytest

from scripts.send_audit import verify, verify_losses
from scripts.send_report import report
from scripts.send_trial import OUTPUT, Case

RUNS = OUTPUT / "runs"


def test_every_control_and_intervention_obeys_the_manifest():
    answer = report()
    counts = answer["all"]["counts"]
    assert counts["trials"] == 3 * 7 * 2 * 2 * 7 * 3
    assert counts["required"] == 3 * 7 * 2 * 7 * 3 * (3 + 10) * 3
    faults = 3 * 2 * 2 * 7 * 3
    assert counts["returns"] == dict(
        complete=counts["required"] - 2 * faults, timeout=faults, error=faults
    )
    assert counts["delivered"] == counts["required"] - faults
    assert counts["obligations"] == faults
    assert counts["command_bytes"] == counts["delivered"] * 80
    assert counts["response_bytes"] == counts["returns"]["complete"] * 3 + faults
    samples = answer["all"]["samples"]
    for name in ("first_cancel", "replace"):
        assert samples[name]["missing"] == faults
        assert samples[name]["n"] + faults == counts["trials"]
    assert len(answer["profiles"]) == counts["trials"] // 3
    assert all(p["hold"] and not p["eligible_for_retest"] for p in answer["profiles"])
    assert len(answer["paired"]) == 13
    for effects in answer["paired"]:
        costs = effects["delta"]
        assert costs["first_new"]["n"] == effects["trials"]
        assert costs["replace"]["n"] + costs["replace"]["missing"] == effects["trials"]
    for key in ("warm/off", "warm/observe1", "warm/observe2", "warm/observe4"):
        assert answer["groups"][key]["counts"]["preparations"] == 0
    assert answer["groups"]["selection/observe"]["counts"]["changed"] == 0
    assert answer["groups"]["selection/off"]["counts"]["changed"] == 0
    assert answer["groups"]["selection/apply"]["counts"]["changed"] > 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("generation", 2),
        ("outstanding", 2),
        ("hash", "x"),
        ("held", 0),
        ("peer_ns", 0),
        ("warmed", True),
        ("link", "retired"),
        ("written", 79),
        ("returned_ns", 2**63),
        ("cpu_ns", 0),
        ("rows", []),
    ],
)
def test_one_changed_quantity_time_or_route_fails_verification(field, value):
    original = json.loads(gzip.decompress((RUNS / "0-steady-3.json.gz").read_bytes()))[0]
    spec = Case(**original["case"])
    verify(original, spec)
    entry = original if field in original else original["rows"][0]
    assert field in entry and entry[field] != value
    entry[field] = value
    with pytest.raises(ValueError):
        verify(original, spec)


def test_one_missing_interruption_fails_verification():
    cases = json.loads((RUNS / "manifest.json").read_bytes())["crashes"]
    verify_losses(cases)
    with pytest.raises(ValueError):
        verify_losses(cases[:-1])
