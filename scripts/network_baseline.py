"""Locate the first missed deadline in the archived M10 recording controls."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from .latency_inputs import LOAD
from .latency_metrics import distribution
from .market_report import (
    ARCHIVE,
    STAGES,
    inspect_public,
    observations,
    read_archive,
    releases,
    require,
    valid_run,
)

OUTPUT = ARCHIVE.parent / "m11-network" / "baseline.json"
SOURCES = ("processing", "concurrent", "confirmation")
POINTS = (*STAGES, "executor", "journal", "write")
BUDGET = LOAD["internal_us"]["new"]


@dataclass(frozen=True)
class Trace:
    load: str
    arm: str
    repeat: int
    index: int
    elapsed: tuple[int, ...]

    def __post_init__(self):
        require(len(self.elapsed) == len(POINTS), "incomplete control")
        require(all(type(t) is int for t in self.elapsed), "invalid timestamp")
        require(all(x <= y for x, y in pairwise((0, *self.elapsed))), "noncausal control")

    @property
    def first(self):
        return next((k for k, v in zip(POINTS, self.elapsed) if v > BUDGET), "on_time")

    @property
    def durations(self):
        return tuple(b - a for a, b in pairwise((0, *self.elapsed)))

    def witness(self):
        return dict(
            load=self.load,
            arm=self.arm,
            repeat=self.repeat,
            index=self.index,
            cumulative_us=dict(zip(POINTS, self.elapsed)),
            stage_us=dict(zip(POINTS, self.durations)),
        )


def timeline(row):
    due = releases(row["load"])
    receipts = observations(row, "A")
    unavailable = set(row["unavailable"])
    issued = {i: (a, b, c) for i, a, b, c, _, _ in row["recording"]["rows"]}
    required = set(range(0, len(due), 20)) - unavailable
    require(
        len(issued) == len(row["recording"]["rows"]) and issued.keys() == required,
        "missing or repeated command",
    )
    for i in sorted(issued):
        origin = row["base"] + due[i]
        times = tuple(at - origin for at in issued[i])
        yield Trace(row["load"], row["arm"]["name"], row["repeat"], i, (*receipts[i], *times))


def breakdown(rows):
    traces = [t for r in rows for t in timeline(r)]
    due = sum(len(range(0, len(releases(r["load"])), 20)) for r in rows)
    first = Counter(t.first for t in traces)
    examples = {}
    for t in traces:
        if t.first not in examples:
            examples[t.first] = t.witness()
    return dict(
        scheduled=due,
        unavailable=due - len(traces),
        required=len(traces),
        first=dict(first),
        intervals_us={
            key: distribution(values)
            for key, values in zip(POINTS, zip(*(t.durations for t in traces)), strict=True)
        },
        completion_us=distribution(t.elapsed[-1] for t in traces),
        witnesses=examples,
    )


def reports(folder=ARCHIVE):
    expected = json.loads((folder / "observed.json").read_bytes())["sha256"]
    reference = inspect_public(folder)
    for label in SOURCES:
        seal, run = read_archive(folder / f"{label}.json.gz")
        require(seal == expected[label], "processing archive changed")
        valid_run(run, *reference, "matrix")
        rows = run["samples"]
        loads = sorted({row["load"] for row in rows})
        yield (
            label,
            dict(
                sha256=seal,
                version=run["version"],
                artifact=run["artifact"],
                deadline_us=BUDGET,
                overall=breakdown(rows),
                loads={key: breakdown([r for r in rows if r["load"] == key]) for key in loads},
            ),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path)
    args = parser.parse_args()
    result = dict(reports())
    if args.write:
        with args.write.open("x") as target:
            json.dump(result, target, indent=2, sort_keys=True)
            target.write("\n")
    else:
        require(result == json.loads(OUTPUT.read_bytes()), "baseline changed")
    for name, data in result.items():
        print(name, data["overall"]["first"], data["loads"]["normal"]["intervals_us"]["journal"])


if __name__ == "__main__":
    main()
