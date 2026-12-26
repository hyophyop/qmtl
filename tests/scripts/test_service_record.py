"""Interpret measurements as historical evidence. Current support needs a new run."""

import json
from pathlib import Path
import pytest

from scripts.service_record import validate


def test_d1_observed_positions():
    original = json.loads(Path("verification/m4-services.json").read_bytes())
    validate(original)
    for stage in ("matrix", "positions", "recovery", "dedicated", "continuous_storage"):
        rows = list(original["installed"])
        rows.pop(next(i for i, r in enumerate(rows) if r["stage"] == stage))
        with pytest.raises(AssertionError):
            validate({**original, "installed": rows})
    observed = next(r for r in original["installed"] if r["stage"] == "positions")
    observed["relative"][0][-1] = -1
    with pytest.raises(AssertionError):
        validate(original)
