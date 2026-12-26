"""Reprice the historical M5 samples. CPU and clocks need not match a new run."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

from qmtl_runtime.kernel import Kernel
from scripts.latency_io import digest
from scripts.latency_metrics import distribution
from scripts.latency_report import report, unpack
from scripts.placement_trial import controller, table, usage

BASE = Path("verification/m5-latency")


def load(p):
    return json.loads(p.read_bytes())


def test_host_runs_and_regression_denominators(kernel_path):
    kernels = set()
    proofs = set()
    for folder, count in [("synthetic", 27), ("market-placement", 9), ("reverse", 17)]:
        root = BASE / folder
        meta = load(root / "manifest.json")
        kernels.add(meta["kernel"])
        results = report(root)["cases"]
        assert len(results) == count
        if folder == "synthetic":
            assert results["stress-ring-150000"]["queue"]["recovered"]
            assert results["stress-queue-150000"]["queue"]["recovered"]
            assert results["stress-ring-150000"]["queue"]["max_waiting"] > 64
            assert results["stress-commands"]["by_role"]["A"]["send"]["n"] == 1500
            assert results["stress-commands"]["by_role"]["A"]["actions"]["replace"]["n"] == 0
            assert results["stress-commands"]["by_role"]["A"]["cancel_to_next_open"]["n"] == 499
            for fault in ("slow", "send", "log", "joint"):
                s = results[f"stress-{fault}"]
                assert s["internal_deadlines"] is False and s["by_role"]["A"]["send"]["missed"] == 1
        if folder == "market-placement":
            row = results["market-peak.book_ticker.0"]
            assert row["quotes"] == 11197
            assert row["by_role"]["A"]["all"]["p999"] == 90_195_000
            assert row["internal_deadlines"] is None
            assert sum(s["quotes"] for k, s in results.items() if k.startswith("market-")) == 12120
        if folder != "market-placement":
            proofs.add(meta["cases"]["normal-python"]["proof"])
            assert results["normal-b1"]["by_role"]["A"]["all"]["n"] == 22
            assert results["normal-control"]["quotes"] == 20
            assert results["normal-control"]["by_role"]["A"]["send"]["n"] == 40
        if folder != "synthetic":
            replay_plans(kernel_path, root, meta)
    assert len(kernels) == len(proofs) == 1


def replay_plans(kernel_path, root, meta):
    recorded = load(root / "placement.json")
    assert recorded["kernel"] == meta["kernel"]
    runs = recorded["usage"]
    for name, summary in runs.items():
        key = f"placement-{name}"
        raw = unpack(root, key, meta["cases"][key])
        assert usage(raw, meta, name) == summary
    assert len(recorded["policies"]) == 36
    with Kernel(kernel_path) as kernel:
        for record in recorded["policies"]:
            k, h, rank = record["k"], record["h"], record["rank"]
            prices = table(runs, meta, k, record["spikes"])
            spec = controller(prices, k=k, h=h, rank=rank, margin=meta["margin_ns"])
            decision = kernel("selectPlan", **spec)
            assert (
                decision["selected"] == record["selected"] and decision["refused"] == record["refused"]
            )
            plan = record["selected"].get("layout")
            if plan is None:
                assert record["paired_net_ns"] is None
            else:
                start = meta["future"][0]

                def later(label):
                    return sum(x["cost"] for x in runs[label]["windows"][start : start + h])

                gain = later("LL") - later(plan) - record["extra_setup_ns"] - record["search_ns"]
                assert record["paired_net_ns"] == gain


def test_account_projections_used_the_same_order_trace():
    base = BASE / "balance"
    runs = load(base / "manifest.json")
    assert [r["build"] for r in runs] == ["before", "after", "after", "before"]
    assert len({r["log"]["proof_digest"] for r in runs}) == 1
    assert len({r["kernel"] for r in runs}) == 2
    for i, description in enumerate(runs):
        raw = (base / f"{i}.json.gz").read_bytes()
        assert digest(raw) == description["sha256"]
        rows = json.loads(gzip.decompress(raw))["samples"]
        assert len(rows) == 2000
        for k, window in enumerate(description["windows"]):
            chunk = rows[k * 500 : (k + 1) * 500]
            assert distribution(x["end"] - x["decode"] for x in chunk) == window["after_decode_ns"]
            assert distribution(x["alloc"] for x in chunk) == window["worker_allocated"]


def test_registered_cost_denominators(kernel_path):
    from scripts.latency_inputs import operation
    from scripts.latency_io import invoke
    from scripts.latency_check import compare
    from scripts.strategy_cases import DEFINITIONS, registered

    d = BASE / "operation"
    manifest = load(d / "manifest.json")
    historical = report(d)["cases"]
    assert len(historical) == 8
    witnesses = []
    for variant, reference in (
        ("builtin", (14, 58, 141, 7504, 13)),
        ("registered", (15, 228, 143, 6252, 9)),
    ):
        names = [key for key in historical if key.endswith(variant)]
        assert len(names) == 4
        records = manifest["cases"]
        assert [records[n]["sdk"] for n in names] == ["python", "rust", "rust", "python"]
        assert len({records[n]["proof"] for n in names}) == 1
        raw = [unpack(d, n, records[n]) for n in names]
        assert all(len(r["samples"]) == 201 and len(r["commands"]) == 1 for r in raw)
        times = [(s["receipt"], s["consumers"][0]) for r in raw for s in r["samples"][1:]]
        assert len(times) == 800
        cycle = distribution(c["decision"] - c["frozen"] for _, c in times)
        end = distribution(c["decision"] - received for received, c in times)
        missed = sum(historical[k]["by_role"]["A"]["decide"]["missed"] for k in names)
        assert (
            tuple(t[k] // 1000 for t in (cycle, end) for k in ("p50", "p99")) + (missed,) == reference
        )
        tape = operation(variant == "registered")
        spec = tape.spec({**DEFINITIONS, "registered": registered()}, speed=100)
        replay = invoke(kernel_path, spec)
        assert compare(tape, spec, replay) is None
        frames = [p["frames"][0] for p in replay.proof[1:]]
        assert all(f["signal"] == (1 if variant == "registered" else None) for f in frames)
        witnesses.append([{k: v for k, v in f.items() if k != "signal"} for f in frames])
    assert witnesses[0] == witnesses[1]
