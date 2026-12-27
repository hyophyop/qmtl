"""Offline verification of published receipts, processing and independent control trials."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from scripts.market_capture import ARCHIVE
from scripts.market_pairs import Copy, signed
from scripts.market_report import check, inspect_public, read_archive, verify
from scripts.market_schedule import Arm


def test_gains_use_the_selected_receipt_not_the_first_clock_reading():
    case = json.loads(Path("contracts/fixtures/market_data.json").read_bytes())
    race, expected = case["input"]["race"], case["expected"]["race"]
    gains = []
    for update in expected["applied"]:
        copies = [
            Copy(path, start, end, i, b"")
            for i, (path, _, u, _, _, start, end) in enumerate(race["copies_in_owner_order"], 1)
            if u == update
        ]
        reference = next(c.received for c in copies if c.path == race["reference_connection"])
        gains.append(signed(reference, copies, copies[0]))
    assert gains == list(
        zip(expected["earliest_gain_us"], expected["selected_gain_us"], strict=True)
    )


def test_public_capture_and_complete_processing_matrix():
    result = verify()
    cells = result["matrix"]["cohorts"]
    assert len(cells) == 20 and sum(r["runs"] for r in cells.values()) == 60
    assert sum(r["scheduled"] for r in cells.values()) == 12600
    assert sum(r["unavailable"] for r in cells.values()) == 120
    assert sum(r["emitted"] for r in cells.values()) == 12480
    assert sum(r["control"]["required"] for r in cells.values()) == 513
    for cell in cells.values():
        assert cell["queue_end"] == cell["omitted"] == cell["repeated"] == 0
        assert cell["control"]["emitted"] == cell["control"]["required"]
    assert cells["disconnect-1"]["unavailable"] == 75
    assert cells["disconnect-8"]["unavailable"] == 15
    for load in ("normal", "burst"):
        assert cells[load + "-shared"]["frames"] * 2 == cells[load + "-split"]["frames"]
        assert result["matrix"]["comparisons"][load + "-split-shared-B"]["record_gain_us"]["n"] > 0


@pytest.fixture(scope="module")
def recording():
    events, opening, spec, _ = inspect_public(ARCHIVE)
    _, run = read_archive(ARCHIVE / "processing.json.gz")
    return run["samples"][0], events, opening, spec


@pytest.mark.parametrize(
    "fault", ["omit", "duplicate", "order", "path", "command", "frame", "file"]
)
def test_reject_changed_or_incomplete_processing_evidence(recording, fault):
    original, events, opening, spec = recording
    sample = deepcopy(original)
    lane = sample["lanes"]["A-BTCUSDT"]["rows"]
    if fault == "omit":
        lane.pop()
    elif fault == "duplicate":
        lane.append(lane[-1])
    elif fault == "order":
        lane[0], lane[1] = lane[1], lane[0]
    elif fault == "path":
        lane[0][1] += 1
    elif fault == "command":
        sample["recording"]["rows"].pop()
    elif fault == "frame":
        sample["copies"][0][-1] += 1
    else:
        lane[0][-1] += 1
    with pytest.raises(ValueError):
        check(sample, Arm("1", 1), "normal", events, opening, spec)
