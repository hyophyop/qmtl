"""Reconstruct original decision clocks, actual availability and disjoint costs."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from itertools import accumulate
from typing import NamedTuple

from qmtl_runtime.dispatch import Authority, evidence_for

from scripts.recording_cost import exchange


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


class Phase(NamedTuple):
    name: str
    start: int
    end: int

    @property
    def duration(self):
        return self.end - self.start


@dataclass(frozen=True)
class Cut:
    count: int
    arrival: int
    before: int
    confirmed: int
    first: int | None
    last: int | None
    probes: list

    @property
    def complete(self):
        return self.last if self.last is not None else self.confirmed

    def check(self, previous, emits, detail, sizes):
        ensure(
            0 < self.arrival <= self.before < self.confirmed and previous <= self.before,
            "nonmonotonic application",
        )
        ensure(
            (self.first is not None) == emits and (self.last is not None) == emits,
            "incomplete or unexpected command",
        )
        if emits:
            ensure(self.confirmed <= self.first <= self.last, "send before commit")
        if not detail:
            ensure(not self.probes, "unexpected probes")
            return
        phase_names = ["snapshot", "kernel", "snapshot", "commit"]
        prior = self.before
        for row, name in zip(self.probes, phase_names, strict=True):
            key, a, b, used, *wire = row
            ensure(
                key == name and prior <= a <= b <= self.confirmed and used >= 0,
                "overlapping phases",
            )
            ensure(wire == (list(sizes) if key == "kernel" else []), "unexpected kernel bytes")
            prior = b

    def segments(self):
        previous = self.before
        if self.probes:
            times = ("entry", "validate", "stage", "before_commit")
            labels = ("read", "kernel", "readback", "commit")
            for point, label, prior in zip(self.probes, labels, times, strict=True):
                _, a, b, *_ = point
                yield Phase(prior, previous, a)
                yield Phase(label, a, b)
                previous = b
        yield Phase("return" if self.probes else "apply", previous, self.confirmed)
        if self.first is not None:
            yield Phase("first", self.confirmed, self.first)
            yield Phase("last", self.first, self.last)


def interval(cuts):
    cursor = cuts[0].arrival
    for i, cut in enumerate(cuts):
        yield Phase("between" if i else "queue", cursor, cut.before)
        yield from cut.segments()
        cursor = cut.complete


def costs(cuts, budget):
    parts = list(interval(cuts))
    start = cuts[0].arrival
    total = cuts[-1].complete - start
    ensure(
        sum(p.duration for p in parts) == total and all(p.duration >= 0 for p in parts),
        "double counted time",
    )
    crossing = next((p.name for p in parts if p.end - start > budget), "met")
    times = Counter()
    for stage in parts:
        times[stage.name] += stage.duration
    return total, crossing, times


def backlog(cuts):
    arrivals = [c.arrival for c in cuts for _ in range(c.count)]
    ensure(arrivals == sorted(arrivals), "reordered arrivals")
    completed = list(accumulate(c.count for c in cuts))
    # Include inputs released while a commit is in progress. A release at
    # the exact outbound boundary belongs to the following interval.
    outstanding = [
        bisect_left(arrivals, c.complete) - done + c.count
        for c, done in zip(cuts, completed, strict=True)
    ]
    peak = max(outstanding)
    first = outstanding.index(peak)
    drained = next(
        i
        for i, c in enumerate(cuts)
        if i >= first and bisect_right(arrivals, c.complete) == completed[i]
    )
    return dict(
        peak=peak,
        peak_to_empty=cuts[drained].complete
        - arrivals[completed[first] - cuts[first].count + peak - 1],
        last_lag=cuts[-1].complete - arrivals[-1],
        max_wait=max(c.before - c.arrival for c in cuts),
    )


def steps(trial, spec, load):
    """Independent of the driver's clock and index lookup."""
    if load == "original":
        return [(None, key, key) for key, _ in trial.events]
    offsets = []
    schedule = 0
    for first, last in spec["paths"][trial.name]:
        if first in spec["triggers"]:
            schedule += spec["spacing_us"][load] * 1000
        offsets.append((schedule, first, last))
    return offsets


def inspect(row, trial, case, spec, expected, load, batched, detail, sync, wire):
    flags = ["wal", 1 if sync == "process_wal" else 2, 1]
    ensure(row["flags"] == flags and row["wire"] == wire, "changed journal or sink")
    ensure(row["start"] < row["prepared"], "impossible preparation")
    cuts = tuple(Cut(*v) for v in row["cuts"])
    n = expected["events"][trial.name]
    size = expected["commits"][trial.name] if batched and load != "original" else n
    ensure(len(cuts) == size and len(trial.events) == n, "incorrect count")
    heads = {}
    bodies = [evidence_for(e, Authority.SENDER) for _, e in trial.events]
    windows = iter(steps(trial, spec, load))
    index = 0
    prior = barrier = row["prepared"]
    end = None
    for i, cut in enumerate(cuts):
        ensure(
            type(cut.count) is int and 1 <= cut.count <= 3 and index + cut.count <= n,
            "prefix length",
        )
        portion = trial.events[index : index + cut.count]
        keys = [k for k, _ in portion]
        if end is None:
            due, start, end = next(windows)
            ensure(start == keys[0], "wrong window")
        offered = cut.before if due is None else max(barrier, due + row["prepared"])
        ensure(cut.arrival == offered and end not in keys[:-1], "future input or late clock")
        if keys[-1] == end:
            end = None
        if cut.count > 1:
            ensure(
                batched
                and [e["type"] for _, e in portion]
                in (
                    ["quote", "reserve"],
                    ["quote", "send"],
                    ["reserve", "send"],
                    ["quote", "reserve", "send"],
                ),
                "crossed a confirmation boundary",
            )
        ensure(all(k not in case["bytes"] for k in keys[:-1]), "delayed outbound")
        next_index = index + cut.count
        req = {"after": index}
        if cut.count == 1:
            req["event"] = bodies[index]
        else:
            req["events"] = bodies[index:next_index]
        sizes = exchange(req, case["frames"][index:next_index])
        cut.check(prior, keys[-1] in case["bytes"], detail, sizes)
        prior = cut.complete
        if cut.last is not None:
            barrier = prior
        for key in keys:
            heads[key] = i
        index = next_index
    ensure(
        index == n and end is None and next(windows, None) is None and prior <= row["verified"],
        "missing prefix",
    )
    return cuts, heads
