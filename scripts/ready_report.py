"""Independent measurements per load, sink and comparison arm."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from itertools import product
from math import isfinite
from typing import NamedTuple

from scripts.action_report import preflight
from scripts.latency_inputs import LOAD
from scripts.latency_metrics import Outcome, distribution, population
from scripts.ready_metrics import backlog, costs, ensure, inspect


class Arm(NamedTuple):
    build: str
    batch: bool
    detail: bool
    sync: str = "full"


ARMS = {
    "previous": Arm("m8", False, True),
    "previous_plain": Arm("m8", False, False),
    "process_wal": Arm("m8", False, True, "process_wal"),
    "single": Arm("current", False, True),
    "ready": Arm("current", True, True),
    "ready_plain": Arm("current", True, False),
}


COMPARISONS = {
    "previous": ("previous_plain",),
    "single": ("previous",),
    "ready": ("previous", "single", "ready_plain"),
    "process_wal": ("previous",),
    "ready_plain": ("previous_plain",),
}


class Slot(NamedTuple):
    name: str
    sink: str
    traffic: str
    arm: str


def plan(spec):
    """One sequence and its reverse, rotating which arm goes first."""
    all_cells = list(product(spec["paths"], spec["sinks"], ["original", *spec["spacing_us"]]))
    arms = list(ARMS)
    for cycle in range(spec["cycles"]):
        for i, cell in enumerate(all_cells if cycle % 2 == 0 else reversed(all_cells)):
            offset = (cycle + i) % len(arms)
            order = arms[offset:] + arms[:offset]
            for label in order + order[::-1]:
                yield Slot(*cell, label)


class Sample:
    def __init__(self):
        self.actions = defaultdict(list)
        self.phases = defaultdict(list)
        self.totals = defaultdict(list)
        self.late = defaultdict(Counter)
        self.cases = Counter()
        self.bytes = Counter()
        self.counts = Counter()

    def append(self, row, case, trial, cuts, heads):
        self.cases[trial.name] += 1
        self.bytes["commands"] += sum(case["bytes"].values())
        self.counts["events"] += sum(c.count for c in cuts)
        self.counts["commits"] += len(cuts)
        self.counts["commands"] += sum(c.last is not None for c in cuts)
        for key, value in backlog(cuts).items():
            self.totals[key].append(value)
        self.totals["ready_to_done"].append(cuts[-1].complete - row["prepared"])
        self.totals["preparation"].append(row["prepared"] - row["start"])
        self.totals["through_replay"].append(row["verified"] - row["start"])
        for cut in cuts:
            if cut.probes:
                for name, a, b, used, *size in cut.probes:
                    if name == "kernel":
                        self.counts["kernel"] += 1
                        self.bytes["tx"] += size[0]
                        self.bytes["rx"] += size[1]
                    if name in ("commit", "kernel"):
                        self.totals[name].append(b - a)
                        self.totals[name + "_cpu"].append(used)
                        self.totals[name + "_residual"].append(b - a - used)
        for span in trial.intervals:
            run = cuts[heads[span.start] : heads[span.finish] + 1]
            label = span.action
            sent = bool(span.commands)
            limit = 1000 * LOAD["internal_us"][label]
            duration, stage, parts = costs(run, limit)
            channels = [label]
            if label == "replace":
                channels.append(trial.name)
            if span.start == "fill" and not sent:
                channels.append("withdrawn")
            if sent:
                channels.append("required")
                self.totals["critical_commits"].append(len(run))
                if cuts[0].probes:
                    self.counts["commit_alone_late"] += int(parts["commit"] > limit)
                    self.counts["kernel_alone_late"] += int(parts["kernel"] > limit)
                self.counts["before_last"] += int(run[-1].before - run[0].arrival > limit)
                self.counts["after_last"] += int(
                    run[-1].confirmed - run[0].arrival <= limit < duration
                )
                for k, v in parts.items():
                    self.phases[k].append(v)
            for key in channels:
                self.actions[key].append(Outcome(label, duration, None, sent))
                self.late[key][stage] += 1

    def summary(self, spec, expected, arm, load):
        n = spec["cycles"] * 2
        ensure(self.cases == dict.fromkeys(spec["paths"], n), "missing path")
        for key, count in expected["required_per_sink"].items():
            ensure(len(self.actions[key]) == n * count, "incomplete decision population")
        ensure(
            len(self.actions["withdrawn"]) == n * expected["blocked_hedges_per_sink"],
            "lost withdrawal",
        )
        ensure(self.counts["commands"] == n * expected["commands_per_sink"], "command count")
        if arm.batch and load != "original":
            requirements = expected["critical_commits"]
            minimum = sum(
                count * requirements[k]
                for k, count in expected["required_per_sink"].items()
                if k != "replace"
            )
            minimum += requirements["overlap"] + requirements["after_final"]
            ensure(sum(self.totals["critical_commits"]) == minimum * n, "wrong commit unit")
        decisions = {name: population(rows) for name, rows in self.actions.items()}
        return dict(
            counts=dict(self.counts),
            bytes=dict(self.bytes),
            crossings=dict(self.late),
            decisions=decisions,
            phase_ns={k: distribution(v) for k, v in self.phases.items()},
            metrics={k: distribution(v) for k, v in self.totals.items()},
        )


def paired(previous, current):
    """Slots align each path, release policy, sink, cycle and direction."""

    def compare(left, right):
        changes = [b - a for a, b in zip(left, right, strict=True)]
        return dict(
            delta_ns=distribution(changes),
            faster=sum(v < 0 for v in changes),
            same=changes.count(0),
            slower=sum(v > 0 for v in changes),
            worst_pair=changes.index(max(changes)),
        )

    def required(sample):
        return [row.elapsed_ns for row in sample.actions["required"]]

    return dict(
        required=compare(required(previous), required(current)),
        **{
            k: compare(previous.totals[k], current.totals[k])
            for k in ("last_lag", "ready_to_done", "through_replay")
        },
    )


def summarize(raw, spec, expected):
    versions = raw["versions"]
    prior, now = versions["m8"], versions["current"]
    ensure(
        prior["revision"] == spec["current"] and now["revision"] != prior["revision"],
        "wrong versions",
    )
    for version in (prior, now):
        ensure(re.fullmatch("[0-9a-f]{40}", version["revision"]), "invalid revision")
        for identifier in ("kernel", "artifact"):
            ensure(re.fullmatch("[0-9a-f]{64}", version[identifier]), "missing " + identifier)
    for key in ("cases", "platform", "sqlite", "python", "ghc", "cabal", "compiler_abi"):
        ensure(prior[key] == now[key], "different " + key)
    ensure(
        raw["budgets"] == LOAD["internal_us"] and raw["clock"] == spec["clock"],
        "different deadlines",
    )
    index = preflight(dict(budgets=raw["budgets"], clock=raw["clock"], cases=prior["cases"]))
    samples = defaultdict(Sample)
    finish = 0
    for slot, row in zip(plan(spec), raw["samples"], strict=True):
        ensure(
            row["slot"] == list(slot) and finish <= row["start"], "wrong pairing or reused clock"
        )
        ensure(isfinite(row["load1"]) and row["load1"] >= 0, "invalid host load")
        arm = ARMS[slot.arm]
        trial, _, wire = index[slot.name]
        case = prior["cases"][slot.name]
        cuts, heads = inspect(
            row, trial, case, spec, expected, slot.traffic, arm.batch, arm.detail, arm.sync, wire
        )
        samples[slot.traffic, slot.arm, slot.sink].append(row, case, trial, cuts, heads)
        finish = row["verified"]
    results = {}
    for (load, label, sink), group in samples.items():
        report = group.summary(spec, expected, ARMS[label], load)
        report["paired"] = {
            ref: paired(samples[load, ref, sink], group) for ref in COMPARISONS.get(label, ())
        }
        results.setdefault(load, {}).setdefault(label, {})[sink] = report
    return results
