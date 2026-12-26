from copy import deepcopy
import json
from pathlib import Path

import pytest

from qmtl_runtime.kernel import Kernel
from scripts.action_cases import DATA, EXPECTED
from scripts.action_report import comparison, read, report
from scripts.action_trial import collect
from scripts.dispatch_cases import reference
from scripts.latency_io import digest


def test_one_durable_cycle_per_action_and_reject_a_missing_required_write(kernel_path):
    archive = collect(kernel_path, 1)
    for group in report(archive).values():
        assert group["commands"] == 13
        populations = group["populations"]
        assert populations["all"]["n"] == 20
        assert populations["required"]["n"] == 11
        assert populations["conflict"]["n"] == 4
        assert populations["replace"]["n"] == 2
        assert populations["withdrawn"]["n"] == populations["hedge"]["n"] == 1
    corrupt = deepcopy(archive)
    corrupt["samples"][0][4][-1][3] = None
    with pytest.raises(ValueError, match="missing or extra write replace"):
        report(corrupt)
    archive["samples"].pop()
    with pytest.raises(ValueError, match="incomplete denominator"):
        report(archive)


def test_archive_commands_and_budgets(kernel_path):
    folder = Path("verification/m5-actions")
    path = folder / "raw.json.gz"
    sealed = json.loads((folder / "observed.json").read_bytes())
    assert digest(path.read_bytes()) == sealed["sha256"]
    meta = read(path)
    assert meta["runs"] == DATA["runs_per_cell"]
    assert report(meta) == sealed["results"]
    for group in sealed["results"].values():
        assert group["commands"] == EXPECTED["all_commands_per_sink"]
        p = group["populations"]
        assert p["required"]["n"] == 11 * meta["runs"]
        assert p["all"]["n"] == 20 * meta["runs"]
        assert p["withdrawn"]["n"] == EXPECTED["justified_hedge_blocks_per_sink"]
    with Kernel(kernel_path) as kernel:
        for name, case in meta["cases"].items():
            inputs = [e for _, e in case["events"]]
            assert reference(kernel, case["config"], inputs) == case["frames"], name


def test_compare_only_ordered_pairs(kernel_path):
    archive = collect(kernel_path, 1, paired=True)
    for by_sink in comparison(archive).values():
        for results in by_sink.values():
            assert results["commands"] == 26
    archive["samples"][1][0] = "full"
    with pytest.raises(ValueError, match="unpaired trial"):
        comparison(archive)


def test_paired_seal_reuses_input_and_commands():
    folder = Path("verification/m5-actions")
    raw = folder / "paired.json.gz"
    sealed = json.loads((folder / "paired.json").read_bytes())
    assert digest(raw.read_bytes()) == sealed["sha256"]
    meta = read(raw)
    assert meta["comparison_cycles"] == DATA["comparison_cycles"]
    original = read(folder / "raw.json.gz")
    for k in ("cases", "clock", "budgets", "kernel", "platform"):
        assert meta[k] == original[k]
    assert comparison(meta) == sealed["results"]
    for by_sink in sealed["results"].values():
        for results in by_sink.values():
            assert 2 * results["commands"] == EXPECTED["all_commands_per_sink"]
            p = results["populations"]["required"]
            assert p["denominator"] == p["n"] == 11 * meta["runs"]
            assert p["unissued"] == p["pending"] == 0
