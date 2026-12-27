"""Audit worker times and instrumentation cost against scheduled recording controls."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .latency_io import digest, wire
from .market_report import (
    ARCHIVE,
    check,
    compare,
    costs,
    inspect_public,
    read_archive,
    require,
)
from .market_schedule import REVISION
from .network_baseline import OUTPUT, breakdown
from .network_probe import ADOPTION, PROTOCOL, plan
from .network_spans import analyze


def grouped(run, *, options=False):
    events, opened, spec, source, hot = inspect_public(ARCHIVE)
    study = ADOPTION if options else PROTOCOL
    require(run["study"] == digest(study.read_bytes()), "different study")
    require(run["protocol"] == digest(REVISION.read_bytes()), "different workload")
    for key, length in (("version", 40), ("artifact", 64)):
        text = run[key]
        require(len(text) == length and bytes.fromhex(text).hex() == text, "unidentified build")
    require(
        datetime.fromisoformat(run["started"]) < datetime.fromisoformat(run["finished"]), "time"
    )
    groups = defaultdict(lambda: defaultdict(list))
    for (repeat, load, arm, method), sample in zip(plan(options), run["samples"], strict=True):
        row = sample["row"]
        require(row["repeat"] == repeat and sample["method"] == method, "unexpected cell")
        require(sample["source"] == source, "different source")
        require(
            isinstance(sample["spans"], list) and bool(sample["spans"]) == (method == "timed"),
            "wrong instrumentation",
        )
        check(row, arm, load, hot if load == "hotspot" else events, opened, spec)
        require(
            all(
                type(sample[k]) is int and sample[k] > 0
                for k in ("whole_ns", "owner_cpu_ns", "children_cpu_ns", "peak_bytes")
            ),
            "costs",
        )
        require(
            sample["whole_ns"] >= (row["finished"] - row["base"]) * 1000
            and sample["owner_cpu_ns"] >= row["cpu_ns"],
            "partial cost",
        )
        groups[load + "-" + arm.name][method].append(sample)
    return groups


def totals(samples, *, stats=None):
    rows = [s["row"] for s in samples]
    result = stats if stats is not None else costs(rows)
    return dict(
        **{
            k: result[k]
            for k in (
                "scheduled",
                "unavailable",
                "required",
                "omitted",
                "repeated",
                "expired",
                "late",
                "late_decision",
                "frames",
                "application_bytes",
                "journal_body_bytes",
                "decision_bytes",
                "queue_peak",
                "queue_end",
                "capacity_misses",
                "recovery_misses",
                "drain_us",
                "control",
            )
        },
        us={
            k: result["us"][k]
            for k in ("apply", "decision", "record", "control_wait", "control_journal")
        },
        first=breakdown(rows)["first"],
        cpu_ns=sum(s["owner_cpu_ns"] + s["children_cpu_ns"] for s in samples),
        peak_bytes=max(s["peak_bytes"] for s in samples),
        whole_ns=sum(s["whole_ns"] for s in samples),
    )


def difference(off, on):
    return {
        "total_delta": {
            k: on[k] - off[k] for k in ("cpu_ns", "peak_bytes", "whole_ns", "late", "late_decision")
        },
        "record_p99_delta_us": on["us"]["record"]["p99"] - off["us"]["record"]["p99"],
        "control_p99_delta_us": on["control"]["record_us"]["p99"]
        - off["control"]["record_us"]["p99"],
    }


def contrast(group):
    plain, timed = group["plain"], group["timed"]
    off, on = totals(plain), totals(timed)
    samples = analyze((r["row"], r["spans"]) for r in timed)
    require(
        sum(n for k, n in samples["counts"].items() if k.startswith("late_"))
        == on["first"].get("journal", 0),
        "wrong late population",
    )
    return dict(
        plain=off,
        timed=on,
        workers=samples,
        **difference(off, on),
        pairs=[difference(totals([a]), totals([b])) for a, b in zip(plain, timed, strict=True)],
        readers={
            name: compare([s["row"] for s in plain], [s["row"] for s in timed], name)
            for name in ("A", "B")[: plain[0]["row"]["arm"]["readers"]]
        },
    )


def assess(path, evaluate, *, options=False):
    seal, run = read_archive(path)
    return dict(
        sha256=seal,
        **{k: v for k, v in run.items() if k != "samples"},
        cells={key: evaluate(key, group) for key, group in grouped(run, options=options).items()},
    )


def calculate(path: Path):
    return assess(path, lambda _, group: contrast(group))


def report(name, calculate, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--folder", type=Path, default=OUTPUT.parent)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = calculate(args.folder / f"{name}.json.gz")
    index = args.folder / f"{name}.json"
    if args.write:
        with index.open("x") as target:
            json.dump(result, target, indent=2, sort_keys=True)
            target.write("\n")
    else:
        require(wire(json.loads(index.read_bytes())) == wire(result), f"{name} changed")
    return result


def main():
    result = report("probe", calculate, __doc__)
    for key, cell in result["cells"].items():
        counts = cell["workers"]["counts"]
        print(
            key, cell["plain"]["first"], {k: v for k, v in counts.items() if k.startswith("late_")}
        )


if __name__ == "__main__":
    main()
