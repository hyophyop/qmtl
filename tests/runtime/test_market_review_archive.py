"""Rebuild the paired workload and audit the archived local reports without elapsed-time assertions."""

import json
from collections import Counter
from pathlib import Path

import pytest
from qmtl_runtime.assessment import evaluate
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.recording import parse
from qmtl_runtime.transport import encode

from scripts.assessment_probe import cases, run
from scripts.latency_io import digest
from scripts.latency_report import report, unpack
from scripts.market_cases import DATA, WANT, expected_trials, verify_trial

ROOT = Path("verification/m18-review")


def load(name):
    return json.loads((ROOT / (name + ".json")).read_bytes())


def test_first_valid_prefix_keeps_the_same_evidence_and_reduces_repeated_work(kernel_path):
    concurrent, isolated = load("shared"), load("isolated")
    assert concurrent["kernels"] == isolated["kernels"]
    assert isolated["kernels"][0] != isolated["kernels"][1] == load("manifest")["kernel"]
    with Kernel(kernel_path) as kernel:
        for name, draft in cases():
            facts, counts, first = run(evaluate, kernel, parse(draft, kernel))
            assert (first is None) == (name == "missing")
            for study in (concurrent, isolated):
                row = study["results"][name]
                assert row["events"] == len(draft["recording"]["events"])
                assert row["input_digest"] == digest(encode(draft))
                assert row["proof_digest"] == digest(facts)
                assert row["outcome"] == ("evaluation_failed" if name == "missing" else "candidate")
                assert row["after"]["per_run"] == counts
                assert counts["calls"] == 3
                assert (
                    row["before"]["per_run"]["calls"]
                    == dict(B1=3, pair=4, delayed=35, missing=66)[name]
                )
                for side in ("before", "after"):
                    cost = row[side]
                    assert cost["first_ns"]["n"] == (0 if first is None else study["pairs"])
                    assert cost["elapsed_ns"]["n"] == study["pairs"] == 128
                    assert cost["total_ns"] > 0


@pytest.mark.parametrize("root", [ROOT, ROOT / "concurrent"])
def test_independent_obligations_across_installed_sdks_and_sinks(root):
    meta = json.loads((root / "manifest.json").read_bytes())
    first = load("manifest")
    assert meta["kernel"] == first["kernel"]
    assert meta["groups"] == ["review"] and meta["reverse"] is False
    assert meta["rts"] == ["-T", "-N2"] and meta["units"] == "ns"
    assert all(meta["sdk"][sdk]["serialized_bytes"] > 0 for sdk in DATA["load"]["order"])
    results = report(root)["cases"]
    assert len(results) == 32
    assert {root / (name + ".json.gz") for name in results} == set(root.glob("*.json.gz"))
    totals = Counter()
    same_inputs = set()
    for key, metrics in results.items():
        info = meta["cases"][key]
        assert info["proof"] == first["cases"][key]["proof"]
        name = info["name"].removeprefix("review-")
        quotes, blocked, new, amend, x, y = WANT["load"][name]
        assert info["positions"]["positions"] == [["X", x], ["Y", y]]
        assert metrics["quotes"] == quotes
        roles = metrics["by_role"]
        assert roles.keys() == {"A"}
        role = roles["A"]
        assert role["not_decisions"] == 0
        assert role["all"]["n"] == role["decide"]["n"] == quotes
        assert role["actions"]["reject"]["n"] == blocked
        assert role["actions"]["new"]["n"] == new
        assert role["actions"]["amend"]["n"] == amend
        assert role["send"]["n"] == role["send"]["denominator"] == new + amend
        assert role["send"]["pending"] == role["send"]["unissued"] == 0
        assert role["send"]["p999"] is None
        expected = (
            not metrics["queue"]["over"]
            and metrics["queue"]["recovered"] is not False
            and not role["all"]["missed"]
            and not role["decide"]["missed"]
        )
        assert metrics["internal_deadlines"] is expected
        if name in ("delayed", "burst"):
            same_inputs.add(info["proof"])
        totals.update(quotes=quotes, sends=new + amend, holds=blocked)
    assert len(same_inputs) == 1
    assert totals == dict(quotes=4000, sends=1920, holds=184)


def test_changed_raw_frames_and_missing_trials_have_a_local_explanation():
    meta = load("manifest")
    name = "review-delayed-socket-0"
    trial = expected_trials(meta)[name]
    info = meta["cases"].pop(name)
    with pytest.raises(ValueError, match="matrix"):
        expected_trials(meta)
    raw = unpack(ROOT, name, info)
    raw["proof"][2]["frames"][0]["reserved"] += 1
    with pytest.raises(ValueError, match="first difference at 2 DEC-QUOTE-INTENT"):
        verify_trial(name, trial, info, raw)
    raw = unpack(ROOT, name, info)
    raw["cost"]["metrics_bytes"] += 1
    with pytest.raises(ValueError, match="metrics byte count"):
        verify_trial(name, trial, info, raw)
