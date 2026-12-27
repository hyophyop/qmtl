"""Offline verification of published receipts, processing and independent control trials."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from scripts.market_capture import ARCHIVE
from scripts.market_pairs import Copy, signed
from scripts.market_report import check, inspect_public, read_archive, verify
from scripts.market_schedule import PREFIX, Arm, build, rotation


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
    concurrent, confirmation = result["concurrent"], result["confirmation"]
    assert (
        concurrent["version"]
        == confirmation["version"]
        == "c6c5046e3aaf90ecfd087eae2c30d91fbdb1d988"
    )
    assert concurrent["artifact"] == confirmation["artifact"]
    assert result["matrix"]["finished"] < concurrent["started"]
    assert concurrent["finished"] < confirmation["started"]
    for matrix in (result["matrix"], concurrent, confirmation):
        assert_complete(matrix)


def assert_complete(matrix):
    cells = matrix["cohorts"]
    assert len(cells) == 22 and sum(r["runs"] for r in cells.values()) == 66
    assert sum(r["scheduled"] for r in cells.values()) == 13440
    assert sum(r["unavailable"] for r in cells.values()) == 120
    assert sum(r["emitted"] for r in cells.values()) == 13320
    assert sum(r["control"]["required"] for r in cells.values()) == 555
    for cell in cells.values():
        assert cell["queue_end"] == cell["omitted"] == cell["repeated"] == 0
        assert cell["control"]["emitted"] == cell["control"]["required"]
    assert cells["disconnect-1"]["unavailable"] == 75
    assert cells["disconnect-8"]["unavailable"] == 15
    for load in ("normal", "burst"):
        assert cells[load + "-shared"]["frames"] * 2 == cells[load + "-split"]["frames"]
        assert matrix["comparisons"][load + "-split-shared-B"]["record_gain_us"]["n"] > 0


@pytest.fixture(scope="module")
def recording():
    events, opening, spec, _, hot = inspect_public(ARCHIVE)
    _, run = read_archive(ARCHIVE / "processing.json.gz")
    return run["samples"], events, opening, spec, hot


@pytest.mark.parametrize(
    "fault", ["omit", "duplicate", "order", "path", "command", "frame", "file"]
)
def test_reject_changed_or_incomplete_processing_evidence(recording, fault):
    samples, events, opening, spec, _ = recording
    sample = deepcopy(samples[0])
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


def test_no_lookahead_at_replacement_and_hot_symbol_frontiers(recording):
    samples, events, opening, spec, hot = recording
    first = hot[:80]
    assert [i for i, x in enumerate(first) if x.quote.name != "BTCUSDT"] == [26, 53]
    assert [event.quote.name for event in first[26:54:27]] == ["ETHUSDT", "SOLUSDT"]
    assert len(set(e.identity for e in hot)) == len(hot) == 140
    assert rotation([(0, 3)] * PREFIX) == (2, [0, 3])
    assert rotation([(1, 1)] * PREFIX) == (2, [0, 0])
    with pytest.raises(ValueError, match="missing paired"):
        rotation([(12, 4)] * (PREFIX - 1))
    arm = Arm("replace", 2, replace=True)
    sequence = build(arm, "burst", events, opening)
    first_pairs = [s for s in sequence.steps if s.index < PREFIX]
    assert len(first_pairs) == 2 * PREFIX
    assert sequence.replacement["observed_us"] == [55, 0]
    assert max(s.due for s in first_pairs) == sequence.replacement["decision_us"] == 3647
    bad = deepcopy(
        next(r for r in samples if r["load"] == "burst" and r["arm"]["name"] == "replace")
    )
    bad["handoff"]["score_start"] = bad["base"]
    with pytest.raises(ValueError, match="looks ahead"):
        check(bad, arm, "burst", events, opening, spec)
