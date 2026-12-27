"""Rebuild end-to-end M12 counts and matched comparisons from each recorded trial."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from pathlib import Path
from statistics import median

from .latency_inputs import LOAD
from .latency_metrics import distribution
from .market_report import require
from .send_audit import read
from .send_trial import LIMITS, OUTPUT


def selector():
    pairs = json.loads(gzip.decompress((OUTPUT / "selector.json.gz").read_bytes()))
    require(len(pairs) == 3, "missing selector comparison")
    groups = defaultdict(list)
    peaks = defaultdict(list)
    for pair in pairs:
        for build, revision in (("base", "fccb24b2"), ("fast", "d7fee22b")):
            series = pair[build]
            require(
                series["revision"].startswith(revision) and len(series["rows"]) == 30,
                "wrong selector input",
            )
            require(
                pair["base"]["host"] == series["host"]
                and pair["base"]["python"] == series["python"],
                "different host",
            )
            peaks[build].extend(series["peak_128"])
            for result, prior in zip(series["rows"], pair["base"]["rows"], strict=True):
                require(
                    all(result[k] == prior[k] for k in ("selection", "split", "sha256", "n"))
                    and result["n"] == 4096,
                    "changed selection",
                )
                groups[(build, result["split"], result["selection"])].append(result)
    require(len(groups) == 12 and all(len(g) == 15 for g in groups.values()), "selector coverage")
    rows = []
    for (build, split, mode), group in sorted(groups.items()):
        rows.append(
            dict(
                build=build,
                split=split,
                mode=mode,
                cpu_ns=round(median(r["cpu_ns"] / r["n"] for r in group)),
                wall_ns=round(median(r["wall_ns"] / r["n"] for r in group)),
                p50_ns=median(r["prepare_p50_ns"] for r in group),
                p99_ns=median(r["prepare_p99_ns"] for r in group),
            )
        )
    return dict(rows=rows, peak_bytes={k: max(v) for k, v in peaks.items()})


def measures(sample):
    rows = sample["rows"]
    n = sample["case"]["levels"]
    refresh = [row["peer_ns"] for row in rows[n:]]
    return dict(
        first_new=rows[0]["peer_ns"],
        first_cancel=rows[n]["peer_ns"],
        replace=None if None in refresh else max(refresh),
        cpu=sample["cpu_ns"] + sample["kernel_cpu_ns"],
        wall=sample["wall_ns"],
        storage=sample["storage"],
        reads=sum(len(w["reads"]) for w in sample["warm"]),
        recovery=sum(c[2] for c in sample["recovered"]),
    )


DUE = {
    k: LOAD["internal_us"][v] * 1000
    for k, v in (("first_new", "new"), ("first_cancel", "cancel"), ("replace", "replace"))
}


def peak_queue(sample):
    # New and refresh waves each release all members together. A late first
    # wave can still have waiting members when the second becomes due.
    n = sample["case"]["levels"]
    gap = sample["refresh_ns"] - sample["signal_ns"]
    earlier = sum(row["begin_ns"] >= gap for row in sample["rows"][:n])
    return 2 * n + earlier


def summary(group):
    trials = [measures(sample) for sample in group]
    commands = [entry for sample in group for entry in sample["rows"]]
    delivered = [item for item in commands if item["peer_ns"] is not None]
    windows = [window for sample in group for window in sample["warm"]]
    reads = [r for w in windows for r in w["reads"]]
    endings = Counter(x["end"] for x in commands)
    first = {
        key: [trial["rows"][index * trial["case"]["levels"]] for trial in group]
        for index, key in enumerate(("open", "cancel", "replace"))
    }
    samples = {}
    for key, budget in DUE.items():
        costs = [trial[key] for trial in trials]
        samples[key] = dict(
            **distribution([n for n in costs if n is not None]),
            budget=budget,
            missing=costs.count(None),
            late=sum(x is None or x > budget for x in costs),
        )
    for key in ("cpu", "wall", "storage", "recovery"):
        samples[key] = distribution([t[key] for t in trials])
    samples["selector"] = distribution([item["selector_ns"] for item in commands])
    for key in ("begin_ns", "committed_ns", "returned_ns", "peer_ns"):
        samples[key] = distribution([item[key] for item in commands if item[key] is not None])
    counts = dict(
        trials=len(group),
        required=len(commands),
        delivered=len(delivered),
        command_bytes=sum(x["written"] for x in commands),
        response_bytes=3 * endings["complete"] + endings["timeout"],
        warmed=sum(x["warmed"] for x in delivered),
        first_reuse={
            key: dict(
                arrived=sum(x["peer_ns"] is not None for x in cohort),
                warmed=sum(x["peer_ns"] is not None and x["warmed"] for x in cohort),
                reused=sum(x["peer_ns"] is not None and x["reused"] for x in cohort),
            )
            for key, cohort in first.items()
        },
        reused=sum(x["reused"] for x in delivered),
        changed=sum(x["baseline"] != x["link"] for x in commands),
        preparations=len(reads),
        read_errors=sum(x["response_bytes"] != 3 for x in reads),
        read_bytes=sum(r["request_bytes"] + r["response_bytes"] for r in reads),
        warm_cpu_ns=sum(w["cpu_ns"] for w in windows),
        warm_wall_ns=sum(w["wall_ns"] for w in windows),
        returns=dict(endings),
        reconnects=sum(len(s["recovered"]) for s in group),
        obligations=sum(s["held"] - s["case"]["levels"] for s in group),
        reconciling_ns=sum(s["reconcile_ns"] for s in group),
        max_outstanding=max(x["outstanding"] for x in commands),
        max_queue_ns=max(x["begin_ns"] for x in commands),
        max_queue=max(map(peak_queue, group)),
        through_return_ns=max(x["return_ns"] - x["signal_ns"] for x in group),
        max_rss_bytes=max(s["peak_bytes"] for s in group),
        max_warm_cpu_ns=max((w["cpu_ns"] for w in windows), default=0),
        paths=dict(Counter(x["link"] for x in commands)),
        logical_bytes=sum(s["logical_bytes"] for s in group),
        recorded_bytes=sum(s["recorded_bytes"] for s in group),
    )
    holds = [k for k in DUE if samples[k]["late"] > LIMITS["misses"]]
    for key, value, limit in (
        ("selector", samples["selector"]["p99"], "selector_p99_ns"),
        ("warm", counts["max_warm_cpu_ns"], "warm_cpu_ns"),
        ("cpu", samples["cpu"]["max"], "full_cpu_ns"),
        ("rss", counts["max_rss_bytes"], "peak_bytes"),
        ("recovery", (samples["recovery"]["max"] + 999) // 1000, "recovery_us"),
    ):
        if value > LIMITS[limit]:
            holds.append(key)
    if counts["obligations"] or endings["error"] or endings["timeout"]:
        holds.append("interrupted")
    return dict(counts=counts, samples=samples, hold=holds)


def comparisons(study):
    """Only change one dimension. Missing interventions stay in the denominator."""
    measured = {spec: measures(trial) for spec, trial in study.items()}
    for field, arms in (
        ("split", [(False, True)]),
        ("selection", [("off", "observe"), ("observe", "apply"), ("off", "apply")]),
        (
            "warm",
            [
                (a, b)
                for n in (1, 2, 4)
                for a, b in (
                    ("off", f"observe{n}"),
                    (f"observe{n}", f"apply{n}"),
                    ("off", f"apply{n}"),
                )
            ],
        ),
    ):
        for left, right in arms:
            pairs = []
            for spec, a in study.items():
                if getattr(spec, field) != left:
                    continue
                candidate = replace(spec, **{field: right})
                b = study[candidate]
                require(
                    a["manifest"] == b["manifest"] and a["peer_digest"] == b["peer_digest"],
                    "unpaired actions",
                )
                pairs.append((measured[spec], measured[candidate]))
            deltas = {}
            for key in (*DUE, "cpu", "wall", "storage", "recovery", "reads"):
                delta = [
                    b[key] - a[key] for a, b in pairs if a[key] is not None and b[key] is not None
                ]
                deltas[key] = dict(
                    **distribution(delta),
                    worse=sum(x > 0 for x in delta),
                    missing=len(pairs) - len(delta),
                )
            yield dict(axis=field, base=left, candidate=right, trials=len(pairs), delta=deltas)


def profiles(study):
    """Exclude a candidate as soon as an operational objective fails.

    This report can only nominate a controlled retest. It cannot switch
    production routes or convert a recording into exchange evidence.
    """
    groups = defaultdict(list)
    for spec, sample in study.items():
        groups[replace(spec, repeat=0)].append(sample)
    data = {k: summary(samples) for k, samples in groups.items()}
    for spec, result in data.items():
        control = replace(spec, warm="off", selection="off", split=False)
        reference = data[control]
        holds = list(result["hold"])
        if not holds and spec != control:
            if reference["hold"]:
                holds.append("missing_eligible_control")
            else:
                current, prior = result["samples"], reference["samples"]
                if any(current[k]["p99"] > prior[k]["p99"] for k in DUE):
                    holds.append("tail")
                if current["cpu"]["p50"] >= prior["cpu"]["p50"]:
                    holds.append("no_cpu_savings")
        details = asdict(spec)
        del details["repeat"]
        yield dict(profile=details, hold=holds, eligible_for_retest=not holds and spec != control)


def report(folder=OUTPUT / "runs"):
    study = dict(read(folder))
    groups = defaultdict(list)
    for spec, trial in study.items():
        for key in (
            f"levels/{spec.levels}",
            f"case/{spec.fault}",
            f"warm/{spec.warm}",
            f"selection/{spec.selection}",
            f"split/{spec.split}/warm/{spec.warm}/selection/{spec.selection}",
            f"case/{spec.fault}/selection/{spec.selection}",
        ):
            groups[key].append(trial)
    totals = summary(list(study.values()))
    cohorts = {k: summary(group) for k, group in groups.items()}
    return dict(
        all=totals,
        groups=cohorts,
        paired=list(comparisons(study)),
        selector=selector(),
        profiles=list(profiles(study)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=OUTPUT / "runs")
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    result = report(args.folder)
    print(json.dumps(result if args.full else result["all"], sort_keys=True, indent=2))
