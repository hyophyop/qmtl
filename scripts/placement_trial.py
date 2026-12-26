"""Reprice measured plans and check the complete combinations in a later matched window."""

from __future__ import annotations

import argparse
from itertools import product
import json
from pathlib import Path
import re
import subprocess
from time import monotonic_ns

from qmtl_runtime.kernel import Kernel
from .dispatch_cases import case
from .latency_inputs import LOAD
from .latency_io import digest, kernel_path, wire
from .latency_metrics import distribution
from .latency_report import unpack

DATA, EXPECTED = case("placement")
LOCAL = ("LL", "II", "LI", "IL")


def controller(table, *, k, h, margin, rank, search="exhaustive"):
    return {
        "k": k,
        "h": h,
        "margin": margin,
        "rank": rank,
        "residence": 2,
        "age": max(2, k),
        "current": "LL",
        "fallback": [],
        "trials": table,
        "search": search,
    }


def trial(layout, cost, setup, refusal=None):
    return dict(
        layout=layout,
        cost=cost if not refusal else None,
        setup=setup,
        refusal=refusal,
        crossings=layout.count("R"),
    )


def enumeration(kernel):
    paths = ["".join(p) for p in product(DATA["placements"], repeat=2)]
    costs = [n for row in DATA["cost"] for n in row]
    rows = [
        trial(p, [cost], 50, "deadline_B" if p in DATA["late"] else None)
        for p, cost in zip(paths, costs, strict=True)
    ]
    reports = {}
    for search in ("exhaustive", "single"):
        spec = controller(rows, k=1, h=10, margin=30, rank=None, search=search)
        result = kernel("selectPlan", **spec)
        if result["selected"]["layout"] != EXPECTED[search]["chosen"]:
            raise ValueError("control selection drift")
        reports[search] = result
    prices = dict(zip(paths, costs, strict=True))
    gap = (
        prices[reports["single"]["selected"]["layout"]]
        - prices[reports["exhaustive"]["selected"]["layout"]]
    )
    missed = sorted(set(reports["exhaustive"]["qualified"]) - set(reports["single"]["qualified"]))
    if gap != EXPECTED["single"]["gap"] or missed != sorted(EXPECTED["single"]["missed"]):
        raise ValueError("lost candidates")
    return {**reports, "missed": missed, "cost_gap": gap}, rows


def search_usage(path, spec):
    # Do not confuse process creation or idle RPC round trips with pure search.
    command = [path, "+RTS", "-s", "-RTS"]
    message = wire({"op": "selectPlan", **spec}) + b"\n"
    proc = subprocess.run(command, input=message * 128, capture_output=True, check=True, timeout=30)
    if len(proc.stdout.splitlines()) != 128 or not all(
        json.loads(r)["ok"] for r in proc.stdout.splitlines()
    ):
        raise ValueError("search invocation")
    match = re.search(r"([\d,]+) bytes maximum residency", proc.stderr.decode())
    if not match:
        raise ValueError("missing RTS metric")
    with Kernel(path) as kernel:
        kernel("selectPlan", **spec)
        samples = []
        for _ in range(128):
            t = monotonic_ns()
            kernel("selectPlan", **spec)
            samples.append(monotonic_ns() - t)
    return {
        "peak_rts_live_bytes": int(match[1].replace(",", "")),
        "warm_request_ns": distribution(samples),
    }


def usage(data, meta, name):
    """Account for every window with cumulative CPU and last-observed heap residence."""
    size = meta["window_inputs"]
    prices = meta["rates_ns"]
    samples = data["samples"]
    prior = data["header"]["before"]
    prev_time = data["footer"]["begin"]
    roles = tuple(x["consumer"] for x in samples[0]["consumers"])
    windows = []
    for offset in range(0, len(samples), size):
        group = samples[offset : offset + size]
        if len(group) != size:
            raise ValueError("partial window")
        cpu = group[-1]["cpu"] - prior["cpu"]
        total = 0
        payload = 0
        misses = dict.fromkeys(roles, 0)
        waits = 0
        for s in group:
            total += (s["end"] - prev_time) * prior["memory"]
            prev_time = s["end"]
            prior = s
            waits += s["dequeue"] - s["receipt"] > LOAD["queue_wait_us"] * 1000
            for c in s["consumers"]:
                payload += c["encoded_bytes"]
                endpoint = c["writes"][-1]["last"] if c["writes"] else c["decision"]
                misses[c["consumer"]] += endpoint - s["receipt"] > DATA["normal"]["deadline_us"] * 1000
        cost = (
            cpu * prices["cpu_ns"]
            + total * prices["memory_MB_s"] // 10**15
            + payload * prices["storage_byte"]
        )
        windows.append(
            dict(
                cpu_ns=cpu,
                storage_bytes=payload,
                network_bytes=0,
                heap_byte_seconds=total // 10**9,
                cost=cost,
                misses=misses,
                queue_misses=waits,
            )
        )
    if len(windows) != meta["future"][1]:
        raise ValueError("window count")
    # Model one complete extra startup and warm overlap. Real handoff is a separate test.
    startup = data["header"]["before"]["cpu"] - data["header"]["initial"]["cpu"]
    return {
        "layout": name,
        "startup_cpu_ns": startup,
        "overlap_ns": windows[0]["cost"],
        "setup": startup + windows[0]["cost"],
        "windows": windows,
    }


def counts(windows):
    return {role: sum(w["misses"][role] for w in windows) for role in windows[0]["misses"]}


def table(runs, meta, k, spikes):
    end = meta["training"][1]
    result = []
    for key in LOCAL:
        run = runs[key]
        sample = run["windows"][end - k : end]
        rejected = []
        for role, n in counts(sample).items():
            if n:
                rejected.append("deadline_" + role)
        if any(w["queue_misses"] for w in sample):
            rejected.append("queue")
        prices = [w["cost"] for w in sample]
        if key != "LL":
            for n in range(spikes):
                prices[-1 - n] += 2_000_000
        result.append(trial(key, prices, run["setup"], ",".join(rejected) or None))
    return result


def adoption(kernel, meta, runs, *, k, h, spikes, rank):
    """Selection only sees the prefix. The future is charged to the chosen plan."""
    rows = table(runs, meta, k, spikes)
    spec = controller(rows, k=k, h=h, margin=meta["margin_ns"], rank=rank)
    started = monotonic_ns()
    report = kernel("selectPlan", **spec)
    search = monotonic_ns() - started
    selected = report["selected"]
    plan = selected.get("layout")
    begin = meta["future"][0]
    change = plan is not None and plan != "LL"
    verdict = {
        "k": k,
        "h": h,
        "rank": rank,
        "spikes": spikes,
        "search_ns": search,
        "selected": selected,
        "refused": report["refused"],
        "switches": int(change),
    }
    if plan is None:
        return {**verdict, "paired_net_ns": None, "violations": None}
    replay = runs[plan]["windows"][begin : begin + h]
    matched = runs["LL"]["windows"][begin : begin + h]
    effect = sum(a["cost"] - b["cost"] for a, b in zip(matched, replay, strict=True))
    spent = runs[plan]["setup"] if change else 0
    # For h=2, B leaves at the start of future window 3. Both arms now
    # share the measured A-only control and cannot keep the two-reader grant.
    departed = runs["one"]["windows"][begin + h : meta["future"][1]]
    return {
        **verdict,
        "violations": counts(replay),
        "queue_misses": sum(w["queue_misses"] for w in replay),
        "exit": None
        if not departed
        else {
            "remaining": len(departed),
            "violations": counts(departed),
            "reassess": "one",
            "common_cost_ns": sum(w["cost"] for w in departed),
        },
        "extra_setup_ns": spent,
        "matched_ns": effect,
        "paired_net_ns": effect - spent - search,
    }


def arithmetic(kernel):
    results = []
    size = DATA["spikes"]
    for k, spikes in size["windows"]:
        saving = [size["low"]] * spikes + [size["base"]] * (k - spikes)
        rows = [trial("LL", [100] * k, 0), trial("II", [100 - s for s in saving], 50)]
        for rank in (None, size["fraction"]):
            spec = controller(rows, k=k, h=10, margin=30, rank=rank)
            selected = kernel("selectPlan", **spec)["selected"]
            results.append([k, spikes, rank, selected])
    if [r[3]["kind"] for r in results] != ["keep", "prepare", "keep", "keep", "keep", "keep"]:
        raise ValueError("estimator control")
    return results


def evaluate(root, path):
    meta = json.loads((root / "manifest.json").read_bytes())
    if digest(path.read_bytes()) != meta["kernel"]:
        raise ValueError("compare against the timing artifact")
    runs = {}
    proofs = set()
    for plan in (*LOCAL, "one"):
        key = f"placement-{plan}"
        info = meta["cases"][key]
        raw = unpack(root, key, info)
        if plan != "one":
            proofs.add(info["proof"])
        runs[plan] = usage(raw, meta, plan)
    if len(proofs) != 1:
        raise ValueError("private outcomes differ")
    with Kernel(path) as kernel:
        reports, rows = enumeration(kernel)
        sanity = arithmetic(kernel)
        policies = [
            adoption(kernel, meta, runs, k=k, h=h, spikes=n, rank=rank)
            for k, h, n, rank in product(meta["K"], (10, 2), (0, 1, 2), (None, meta["fraction"]))
        ]
    resources = {
        name: search_usage(path, controller(rows, k=1, h=10, margin=30, rank=None, search=name))
        for name in ("single", "exhaustive")
    }
    return {
        "kernel": meta["kernel"],
        "enumeration": reports,
        "search": resources,
        "controls": sanity,
        "policies": policies,
        "usage": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    result = evaluate(args.root, kernel_path())
    args.out.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    for rule in result["policies"]:
        if not rule["spikes"]:
            print(rule["k"], rule["h"], rule["rank"], rule["selected"], rule["paired_net_ns"])


if __name__ == "__main__":
    main()
