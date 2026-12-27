"""Locate the first observed crossing in the preserved per-call M7 recordings."""

import json
from collections import Counter
from pathlib import Path

from scripts.action_report import preflight, read, report
from scripts.latency_io import digest


def historic(archive):
    data = read(archive)
    index = preflight(data)
    totals = report(data)
    counts = {name: Counter() for name in totals}
    stages = {name: Counter() for name in totals}
    causes = {name: Counter() for name in totals}
    examples = {}
    for sample, (name, sink, _, _, stamps, _, _) in enumerate(data["samples"]):
        trial = index[name][0]
        keys = [k for k, _ in trial.events]
        for interval in trial.intervals:
            if not interval.commands:
                continue
            a, b = map(keys.index, (interval.start, interval.finish))
            start = stamps[a][0]
            deadline = data["budgets"][interval.action] * 1000
            last = stamps[b]
            observed = next(
                (
                    x
                    for x, t in zip(("earlier", "last_apply", "first", "last"), last, strict=True)
                    if t - start > deadline
                ),
                "met",
            )
            first = next(
                (
                    (keys[i], phase, t - start)
                    for i in range(a, b + 1)
                    for phase, t in zip(
                        ("entry", "return", "first", "last"), stamps[i], strict=True
                    )
                    if t is not None and t - start > deadline
                ),
                None,
            )
            counts[sink][observed] += 1
            if first is not None:
                stages[sink][f"{first[0]}/{first[1]}"] += 1
                causes[sink][interval.action] += 1
                examples.setdefault(
                    observed,
                    dict(
                        sample=sample,
                        name=name,
                        sink=sink,
                        action=interval.action,
                        trigger=interval.start,
                        crossing=first,
                        last_ns=[t - start for t in last],
                    ),
                )
    for sink in totals:
        required = totals[sink]["populations"]["required"]
        if sum(counts[sink].values()) != required["denominator"] or not (
            sum(stages[sink].values()) == sum(causes[sink].values()) == required["missed"]
        ):
            raise ValueError("inconsistent decision population")
    return dict(
        revision=data["revision"],
        sha256=digest(archive.read_bytes()),
        populations={sink: result["populations"] for sink, result in totals.items()},
        buckets=counts,
        first=stages,
        late=causes,
        examples=examples,
    )


if __name__ == "__main__":
    print(json.dumps(historic(Path("verification/m7-product/load/actions.json.gz")), indent=2))
