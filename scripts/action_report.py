"""Account-action timing from sealed raw observations, excluding transport replies."""

from __future__ import annotations

import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path

from qmtl_runtime.dispatch import command_record
from qmtl_runtime.transport import encode

from .action_cases import DATA, EXPECTED, episode, verify
from .latency_inputs import LOAD
from .latency_io import digest
from .latency_metrics import Outcome, distribution, population


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def preflight(meta):
    if meta["budgets"] != LOAD["internal_us"] or meta["clock"] != "perf_counter_ns":
        raise ValueError("changed basis")
    index = {}
    for name in DATA["paths"]:
        recorded = meta["cases"][name]
        trial = episode(name)
        if encode(recorded["events"]) != encode(trial.events) or recorded["config"] != trial.config:
            raise ValueError("unmatched inputs")
        frames = verify(trial, recorded["frames"])
        payloads = {k: encode(command_record(row)) for k, row in frames.items() if "command" in row}
        if recorded["bytes"] != {k: len(v) for k, v in payloads.items()}:
            raise ValueError("changed command size")
        commands = {frames[k]["command"]["id"]: k for k in payloads}
        if list(commands) != [key for action in trial.intervals for key in action.commands]:
            raise ValueError("command assigned twice or left outside decision")
        index[name] = (trial, commands, digest(b"".join(payloads.values())))
    return index


def report(meta):
    index = preflight(meta)
    actions = defaultdict(lambda: defaultdict(list))
    auxiliary = defaultdict(lambda: defaultdict(list))
    cells = defaultdict(int)
    previous = 0
    for name, sink, begin, prepared, stamps, end, actual in meta["samples"]:
        trial, commands, want = index[name]
        if sink not in DATA["sinks"] or actual != want:
            raise ValueError("wire mismatch")
        cells[sink, name] += 1
        rows = dict(zip((k for k, _ in trial.events), stamps, strict=True))
        clock = [previous, begin, prepared]
        for key, (start, record, first, last) in rows.items():
            clock.extend([start, record])
            wrote = key in commands.values()
            if wrote != (first is not None) or wrote != (last is not None):
                raise ValueError(f"missing or extra write {key}")
            if wrote:
                clock.extend([first, last])
        clock.append(end)
        if clock != sorted(clock):
            raise ValueError("clock regression")
        previous = end
        populations = actions[sink]
        times = auxiliary[sink]
        times["preparation"].append(prepared - begin)
        times["commit_stale"].append(rows["stale"][1] - rows["stale"][0])
        times["retry"].append(rows["retry"][1] - rows["stale"][1])
        populations["conflict"].append(
            Outcome("conflict", rows["stale"][1] - rows["stale"][0], None, False)
        )
        for span in trial.intervals:
            start = rows[span.start][0]
            finish = rows[span.finish]
            wrote = bool(span.commands)
            elapsed = (finish[3] if wrote else finish[1]) - start
            row = Outcome(span.action, elapsed, None, wrote)
            populations["all"].append(row)
            populations[span.action].append(row)
            if wrote:
                populations["required"].append(row)
            if span.action == "replace":
                populations[name].append(row)
            if span.start == "fill" and not wrote:
                populations["withdrawn"].append(row)
            times[span.action + "_through_commit"].append(finish[1] - start)
            for command in span.commands:
                _, committed, first, last = rows[commands[command]]
                times[span.action + "_" + command + "_first"].append(first - start)
                times[span.action + "_" + command + "_last"].append(last - start)
                times[span.action + "_" + command + "_write"].append(last - committed)
    result = {}
    for sink in DATA["sinks"]:
        counts = {k: cells[sink, k] for k in DATA["paths"]}
        if set(counts.values()) != {meta["runs"]}:
            raise ValueError("incomplete denominator")
        commands = sum(n * len(EXPECTED[name]["commands"]) for name, n in counts.items())
        decisions = {k: population(rows) for k, rows in actions[sink].items()}
        stages = {k: distribution(ns) for k, ns in auxiliary[sink].items()}
        result[sink] = dict(cells=counts, commands=commands, populations=decisions, stages=stages)
    return result


def comparison(meta):
    """Require each contiguous pair to differ in synchronization alone."""
    if meta["order"] != DATA["order"] or meta["runs"] != 2 * meta["comparison_cycles"]:
        raise ValueError("invalid pair counts")
    by_mode = {k: [] for k in DATA["sync"]}
    samples = iter(meta["samples"])
    end = 0
    order = [(k, t) for k in DATA["paths"] for t in DATA["sinks"]]
    for i in range(meta["comparison_cycles"]):
        for name, sink in order if i % 2 == 0 else reversed(order):
            for mode in DATA["order"]:
                row = next(samples, None)
                if not row or row[:3] != [mode, name, sink] or row[3] < end:
                    raise ValueError(f"unpaired trial {i}/{mode}/{name}/{sink}")
                end = row[-2]
                by_mode[mode].append(row[1:])
    if next(samples, None) is not None:
        raise ValueError("extra sample")
    return {mode: report({**meta, "samples": rows}) for mode, rows in by_mode.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    meta = read(args.raw)
    if "comparison_cycles" in meta:
        if meta["comparison_cycles"] != DATA["comparison_cycles"]:
            raise ValueError("different comparison count")
        results = comparison(meta)
        groups = results
    else:
        if meta["runs"] != DATA["runs_per_cell"]:
            raise ValueError("different sample count")
        results = report(meta)
        groups = {"full": results}
    print("sync sink class n p50_ns p99_ns max_ns missed")
    for label, sinks in groups.items():
        for sink, group in sinks.items():
            for key, r in group["populations"].items():
                print(label, sink, key, *(r[k] for k in ("n", "p50", "p99", "max", "missed")))
    if args.out:
        data = {"sha256": digest(args.raw.read_bytes()), "results": results}
        with args.out.open("x") as out:
            out.write(json.dumps(data, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
