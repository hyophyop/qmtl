"""Recompute M8 receipts and workloads from the committed evidence."""

import gzip
import json
from pathlib import Path

import pytest

from scripts.consistency_cost import MODES, summarize, verify
from scripts.dispatch_cases import case

ROOT = Path("verification/m8-consistency")
UPGRADE = json.loads((ROOT / "from-M7.json").read_bytes())


def test_m7_project_preserves_receipts_without_granting_authority():
    source, expected = case("operator_upgrade")
    assert UPGRADE["origin"] == source["from"]
    assert UPGRADE["baseline"] == source["base"]
    assert UPGRADE["before"] == dict.fromkeys(source["roles"], source["schema"])
    for step in ("partial", "final"):
        assert UPGRADE[step] == dict(zip(source["roles"], expected[step], strict=True))
    for step in ("partial_rollback", "rollback"):
        assert UPGRADE[step]["reason"] == expected["rollback"]
    assert UPGRADE["history_matching"] and UPGRADE["receipt_matching"]
    assert [UPGRADE["applied"], UPGRADE["ack"]] == expected["events"]
    assert UPGRADE["permission"]["denied"] == "read_revoked"
    assert UPGRADE["trade"] is expected["trade"]
    assert UPGRADE["old_artifact"] != UPGRADE["new_artifact"]
    obligations = UPGRADE["obligations"]
    assert obligations["operator"] == {
        "allowed": expected["authorization"],
        "position": expected["position"],
        "receipts": expected["old_receipts"],
        "reservations": expected["outstanding"],
    }
    assert obligations["campaign"]["after_late_notice"] == expected["final_balance"]
    for name in ("campaign", "simulation"):
        assert obligations[name]["receipt_matching"]
        assert obligations[name]["extra_commands"] == expected["new_orders"]


@pytest.mark.parametrize("folder", ["first", "cost"])
def test_consistency_archive(folder):
    results = verify(ROOT / folder)
    for mode in MODES:
        group = results[mode]
        assert group["m7"]["artifact"] == UPGRADE["old_artifact"]
        if folder == "cost":
            assert group["candidate"]["artifact"] == UPGRADE["new_artifact"]
            assert group["candidate"]["revision"] == UPGRADE["revision"]
        for build in group.values():
            for job in ("analysis", "campaign"):
                assert build[job]["single"]["call_ns"]["n"] == 288
                assert build[job]["burst"]["drain_ns"]["n"] == 24


@pytest.mark.parametrize(
    "change",
    [
        "missing_build",
        "same_revision",
        "missing_effect",
        "short_block",
        "repeated_block",
        "missing_response",
        "missing_checkpoint",
        "missing_call",
        "zero_bytes",
    ],
)
def test_cannot_shrink_the_comparison(change):
    request = json.loads(gzip.decompress((ROOT / "cost/raw.json.gz").read_bytes()))
    mode = request["modes"][MODES[0]]
    sample = mode["samples"][0]
    builds = mode["versions"]
    volume = builds["candidate"]["volume"]
    match change:
        case "missing_build":
            del builds["checked"]
        case "same_revision":
            builds["candidate"]["revision"] = builds["m7"]["revision"]
        case "missing_effect":
            volume["applied"] -= 1
        case "short_block":
            mode["samples"].pop()
        case "repeated_block":
            mode["samples"][-1] = sample
        case "missing_response":
            sample["batches"]["campaign_burst"].pop()
        case "missing_checkpoint":
            volume["checkpoint"].pop()
        case "missing_call":
            volume["shares"].pop()
        case "zero_bytes":
            volume["shares"][0][1] = 0
    with pytest.raises(ValueError):
        summarize(request)


@pytest.mark.parametrize("locale", ["ko", "en"])
def test_consistency_tables_use_the_final_population(locale):
    text = Path(f"docs/{locale}/verification/consistency.md").read_text()
    expected = []
    for mode, builds in verify(ROOT / "cost").items():
        for job in ("campaign", "analysis"):
            for name, version in builds.items():
                report = version[job]
                single, drain = report["single"]["call_ns"], report["burst"]["drain_ns"]
                series = single["p50"], single["p99"], single["max"], drain["p50"], drain["max"]
                row = [mode, job, name, *(f"{ns / 1e6:.3f}" for ns in series)]
                expected.append("| " + " | ".join(row) + " |")
    rows = [r for r in text.splitlines() if any(r.startswith(f"| {mode} |") for mode in MODES)]
    assert rows == expected
