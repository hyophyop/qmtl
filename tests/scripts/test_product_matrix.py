"""A fresh product review must account for valuation and each installed receiver."""

import gzip
import json
from itertools import product
from pathlib import Path

import pytest

from scripts.campaign_trial import MODES, SDKS
from scripts.product_evidence import installed, summarize

ARCHIVE = Path(__file__).resolve().parents[2] / "verification/m7-product"


@pytest.fixture
def matrix():
    # Reuse the unchanged M7 observations. Only the added stages are synthetic.
    raw = json.loads(gzip.decompress((ARCHIVE / "raw.json.gz").read_bytes()))
    rows = raw["matrix"]
    for sdk, mode in product(SDKS, MODES):
        rows.insert(
            -1,
            dict(
                stage="valuation",
                sdk=sdk,
                mode=mode,
                summary=[2, 2, 0, 99180, 4, 20, 380, 101180],
                source=dict(
                    at_ms=950,
                    feed="recorded",
                    market="X",
                    origin="recorded",
                    seq=60,
                    session="session",
                ),
                applied=[["X", 42]],
            ),
        )
    for sdk, path in [*product(SDKS, ("local", "connect")), ("qmtl-client", "connect")]:
        rows.insert(
            -1,
            dict(
                stage="typed_market",
                sdk=sdk,
                path=path,
                requested=[1, 1, 4, 1, 1, 12],
                graphs=["af1b1d237e4aa5b950f9dff50adfd170ae97092dfaecfb0b8216c3b76ba289b2"] * 3
                + ["75ed512de836f0a429c3600308888e2fe72490b303ff7f4eb82b0b704ac83e01"] * 3,
                active=0,
                stopped=True,
            ),
        )
    return rows, raw["version"]["artifact"]


def test_current_and_historical_matrices_have_independent_requirements(matrix):
    rows, artifact = matrix
    assert len(installed(rows, artifact, 2)[0]) == 4
    with pytest.raises(AssertionError):
        installed(rows, artifact, 1)
    raw = json.loads(gzip.decompress((ARCHIVE / "raw.json.gz").read_bytes()))
    campaign = json.loads((ARCHIVE / "campaign/observed.json").read_bytes())
    assert len(summarize(raw, campaign)["pairs"]) == 4
    raw["version"]["sha256"]["market_data.py"] = "0" * 64
    campaign["version"] = raw["version"]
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
