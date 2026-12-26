"""Recheck archived decisions, fixed inputs, ledgers and denial paths."""

import gzip
import json
from pathlib import Path

import pytest

from scripts.campaign_trial import summarize, verify


EVIDENCE = Path("verification/m6-campaign")


def load():
    return json.loads(gzip.decompress((EVIDENCE / "raw.json.gz").read_bytes()))


def test_installed_campaign_pair_evidence():
    verify(EVIDENCE)
    raw = load()
    version = raw["version"]
    assert not version["modified"] and version["ghc"] == "9.14.1"
    assert version["commit"] == "9b6a62c24aef04cf323d5028bc531e96315fcd5e"
    assert all(r["world"]["summary"][2] == 0 for r in raw["trials"].values())


@pytest.mark.parametrize("mutation", ["input", "decision", "balance", "late", "binding", "timer"])
def test_invalid_archive_cannot_supply_a_new_summary(mutation):
    raw = load()
    pair = raw["trials"]["qmtl-rs/distributed/incident"]
    second = pair["reports"]["B"]
    if mutation == "input":
        second["binding"]["input"] = "other"
    elif mutation == "decision":
        second["rows"][0]["judged"] = not second["rows"][0]["judged"]
    elif mutation == "balance":
        pair["world"]["summary"][2] += 1
    elif mutation == "late":
        pair["divergence_rows"][0]["event"]["seq"] = 61
    elif mutation == "binding":
        pair["world"]["members"][0]["proof"] = second["proof"]
    else:
        pair["timings"]["B"]["first_judgment_ns"] = 0
    with pytest.raises(AssertionError):
        summarize(raw)
