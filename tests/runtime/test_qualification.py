"""Archived measurements can explain a hold, but never qualify the current deployment."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import pytest
from qmtl_runtime.action_reference import ACTION_SAMPLE, FIELDS, REFERENCE
from qmtl_runtime.qualification import Compliance, qualification
from scripts.campaign_cases import body


def test_both_historical_stages_retain_their_actual_denominators():
    folder = Path(__file__).resolve().parents[2] / "verification" / "m5-actions"
    observed = json.loads((folder / "observed.json").read_text())
    assert (
        sha256((folder / "raw.json.gz").read_bytes()).hexdigest() == observed["sha256"] == ACTION_SAMPLE
    )
    fields = ["n", "missed", "unissued", "pending", "p99"]
    assert FIELDS == fields[:-1] + ["p99_ns"]
    assert REFERENCE == {
        stage: {
            kind: [values[k] for k in fields] for kind, values in measurement["populations"].items()
        }
        for stage, measurement in observed["results"].items()
    }


def test_socket_completion_does_not_prove_host_recovery():
    sample = Compliance(10, 0, 0, 0, True, True, "process", True)
    assert sample.hold("host") == "unverified_recovery"
    assert sample.hold("process") is None
    assert replace(sample, recoverable="host").hold("host") is None
    for changed, why in [
        ({"bound": False}, "unmatched_scope"),
        ({"recorded": False}, "missing_record"),
        ({"required": 0}, "missing_record"),
        ({"unissued": 1}, "incomplete_dispatch"),
        ({"pending": 1}, "incomplete_dispatch"),
        ({"socket": False}, "incomplete_dispatch"),
        ({"late": 1}, "deadline_exceeded"),
    ]:
        assert replace(sample, **changed).hold("process") == why


@pytest.mark.parametrize(
    "failure,required", [("host", False), ("host", True), ("process", True), ("process", False)]
)
def test_explicit_scope_and_unsupported_guarantees(failure, required):
    plan = body()
    plan["latency"] = "required" if required else "exploratory"
    plan["load"].update(budget_us=5000 if required else None, failure=failure)
    result = qualification(plan, "new-build", "distributed", {"quotes": 20})
    assert result["scope"]["build"] == "new-build"
    assert result["scope"]["observed"] == {"quotes": 20}
    assert result["scope"]["failure"] == failure
    assert result["current"]["socket"] is None and not result["current"]["qualified"]
    assert result["reference"]["matches_current"] is False
    assert result["finding"] == ("unqualified" if required or failure == "host" else None)
    assert ("unverified_host" in result["reasons"]) == (failure == "host")
