"""A fresh product review must account for valuation and each installed receiver."""

import gzip
import json
from pathlib import Path

import pytest

from scripts.product_evidence import installed, summarize
from scripts.product_trial import verify

ROOT = Path(__file__).resolve().parents[2] / "verification"
ARCHIVE = ROOT / "m10-receiver/installation"


def original():
    return json.loads(gzip.decompress((ARCHIVE / "raw.json.gz").read_bytes()))


@pytest.fixture
def matrix():
    raw = original()
    return raw["matrix"], raw["version"]["artifact"]


def test_current_and_historical_matrices_have_independent_requirements(matrix):
    verify(ROOT / "m7-product")
    verify(ARCHIVE)
    rows, artifact = matrix
    assert len(installed(rows, artifact, 2)[0]) == 4
    with pytest.raises(AssertionError):
        installed(rows, artifact, 1)


def test_current_capture_cannot_claim_the_earlier_format():
    raw = original()
    campaign = json.loads((ARCHIVE / "campaign/observed.json").read_bytes())
    assert raw["format"] == 2
    raw["format"] = 1
    raw["matrix"] = [r for r in raw["matrix"] if r["stage"] not in ("typed_market", "valuation")]
    with pytest.raises(AssertionError):
        summarize(raw, campaign)


@pytest.mark.parametrize(
    "stage,mutate",
    [
        ("valuation", lambda row: row["source"].update(seq=42)),
        ("valuation", lambda row: row.update(applied=[["X", 60]])),
        ("valuation", lambda row: row["summary"].pop()),
        ("typed_market", lambda row: row.update(active=1)),
        ("typed_market", lambda row: row.update(stopped=False)),
        ("typed_market", lambda row: row["graphs"].reverse()),
        ("typed_market", lambda row: row["requested"].pop()),
    ],
)
def test_matrix_checks_values_not_just_counts(matrix, stage, mutate):
    rows, artifact = matrix
    mutate(next(r for r in rows if r["stage"] == stage))
    with pytest.raises(AssertionError):
        installed(rows, artifact, 2)


def test_repeated_sdk_cannot_replace_the_portable_client(matrix):
    rows, artifact = matrix
    client = next(r for r in rows if r.get("sdk") == "qmtl-client")
    rows.remove(client)
    with pytest.raises(AssertionError):
        installed(rows, artifact, 2)
    rows.insert(-1, dict(client, sdk="qmtl"))
    with pytest.raises(ValueError):
        installed(rows, artifact, 2)
