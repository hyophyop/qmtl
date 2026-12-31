"""Recheck archived decisions, fixed inputs, ledgers and denial paths."""

import gzip
import json
from pathlib import Path

import pytest

from scripts.campaign_trial import summarize, verify


EVIDENCE = Path("verification/m6-campaign")


def load(directory: Path = EVIDENCE):
    return json.loads(gzip.decompress((directory / "raw.json.gz").read_bytes()))


def test_installed_campaign_pair_evidence():
    verify(EVIDENCE)
    raw = load()
    version = raw["version"]
    assert not version["modified"] and version["ghc"] == "9.14.1"
    assert version["commit"] == "9b6a62c24aef04cf323d5028bc531e96315fcd5e"
    assert all(r["world"]["summary"][2] == 0 for r in raw["trials"].values())


def test_archived_decisions_survive_the_recording_summary_change():
    """Compare decisions across the two builds without borrowing either build's timings."""
    later = Path("verification/m46-recording-summary/campaign")
    verify(later)
    baseline, extended = (load(path)["trials"] for path in (EVIDENCE, later))
    assert baseline.keys() == extended.keys() and len(baseline) == 8
    rows = 0
    for scenario, before in baseline.items():
        after = extended[scenario]
        assert after["divergence"] == before["divergence"] == (22 if scenario.endswith("/incident") else None)
        assert after["divergence_rows"] == before["divergence_rows"]
        assert before["reports"].keys() == after["reports"].keys() == {"A", "B", "C"}
        for slot, original in before["reports"].items():
            repeated = after["reports"][slot]
            for field in ("rows", "observations", "judgments", "evaluation", "orders", "simulation", "state"):
                assert original[field] == repeated[field], (scenario, slot, field)
            rows += len(original["rows"])
    assert rows == 404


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


def test_reviewed_ledger_and_both_upgrade_paths_use_the_same_executable():
    directory = Path("verification/m6-review")
    verify(directory / "campaign")
    version = json.loads((directory / "campaign/observed.json").read_bytes())["version"]
    assert version["commit"] == "4e7a4bbb25dac26d748f8e570717b39b67d5d0f4"
    assert not version["modified"]
    for source, initial in [("M4", 2), ("M5", 3)]:
        result = json.loads((directory / f"from-{source}.json").read_bytes())
        assert (
            result["origin"] == source
            and result["revision"] == "f4281f3e5c05aae805061c3bdca595b69d97aa49"
        )
        assert (
            result["new_artifact"] == version["artifact"]
            and result["kernel"] == version["sha256"]["qmtl-kernel"]
        )
        assert result["baseline_kernel"] != result["kernel"] and not result["trade"]
        assert result["before"] == dict.fromkeys(("events", "world", "gateway", "dag"), initial)
        assert result["partial"] == dict(world=4, events=4, gateway=initial, dag=initial)
        assert result["final"] == dict.fromkeys(result["before"], 4)
        assert result["mixed_build"] == dict(code="configuration_mismatch", stage="artifact")
        assert (
            result["partial_rollback"]["reason"]
            == result["rollback"]["reason"]
            == "configuration_mismatch"
        )
        assert result["receipt_matching"] and result["history_matching"]
        assert result["applied"] == result["ack"] == 20
        assert result["obligations"] == (
            {}
            if source == "M4"
            else dict(
                simulation=dict(
                    receipt_matching=True,
                    orders=1,
                    reserved=1,
                    extra_commands=0,
                    before_withdrawal="artifact_mismatch",
                    post_stop="artifact_mismatch",
                )
            )
        )
