from copy import deepcopy
import gzip
import json
from pathlib import Path
import pytest

from scripts.budget_trial import DATA, EXPECTED, digest, execute, verify


def test_actual_authority_round_trips_and_first_divergence(kernel_path):
    data = execute(kernel_path, 1)
    verified = verify(data)
    trials = len(DATA["orders"])
    for i, (name, _, _) in enumerate(DATA["work"]):
        central = verified["central/" + name]["counts"]
        delegated = verified["delegated/" + name]["counts"]
        assert central["conflicts"] == trials * EXPECTED["central_version_conflicts"][i]
        assert (
            delegated.get("extension_success", 0) == trials * EXPECTED["delegated_extra_successes"][i]
        )
        assert delegated["idle_units"] == trials * EXPECTED["delegated_unused"][i]
    missing = deepcopy(data)
    missing["samples"][1]["decisions"][1][-1].pop()
    with pytest.raises(ValueError, match="1/central/fit/0/calls"):
        verify(missing)
    data["samples"][2]["charged"] = 0
    with pytest.raises(ValueError, match="2/delegated/fit/0/idle"):
        verify(data)


def test_archived_budget_schedule_and_frames():
    root = Path("verification/m5-budget")
    body = (root / "raw.json.gz").read_bytes()
    raw = json.loads(gzip.decompress(body))
    sealed = json.loads((root / "observed.json").read_bytes())
    assert digest(body) == sealed["sha256"]
    assert raw["runs"] == DATA["runs"]
    assert verify(raw) == sealed["results"]
