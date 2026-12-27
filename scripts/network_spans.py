"""Reconcile timed worker transactions against the actual accepted ledger rows."""

from __future__ import annotations

from collections import defaultdict

from .latency_metrics import distribution
from .market_report import releases, require
from .network_baseline import BUDGET

CONTROL = ("snapshot", "kernel", "snapshot", "commit")
STORAGE = ("owner", "commit")


def samples_for(row, spans):
    """Keep separate clocks for concurrent lanes. Durations below are nanoseconds."""
    commands = {
        i: (started, committed, sent)
        for i, started, committed, sent, *_ in row["recording"]["rows"]
    }
    due = releases(row["load"])
    samples = defaultdict(list)
    lanes = defaultdict(list)
    totals = defaultdict(int)

    for key, submitted, start, end, cpu, components in spans:
        stage, *identity = key
        require(
            all(type(t) is int for t in (start, end, cpu))
            and (submitted is None or type(submitted) is int)
            and all(type(v) is int for part in components for v in part[1:]),
            "non-integral worker counters",
        )
        profile = CONTROL if stage == "control" else STORAGE
        require(
            stage in ("control", "select", "apply", "hold") and 0 < start <= end and cpu >= 0,
            "bad span",
        )
        require(tuple(x[0] for x in components) == profile, "missing or unordered parts")
        if stage == "control":
            (index,) = identity
            require(type(index) is int and submitted is None and index in commands, "extra control")
            deadline = row["base"] + due[index] + BUDGET
            _, committed, _ = commands[index]
            # Subdivide only the controls whose first late boundary was the journal.
            if commands[index][0] <= deadline < committed:
                labels = (
                    "open",
                    "snapshot",
                    "validate",
                    "kernel",
                    "changes",
                    "recheck",
                    "check",
                    "commit",
                    "after",
                )
                ends = [time // 1000 for part in components for time in part[1:3]]
                crossing = next(
                    name for name, t in zip(labels, [*ends, committed], strict=True) if t > deadline
                )
                totals["late_" + crossing] += 1
        before = start
        totals[stage] += 1
        samples[f"{stage}_worker_cpu"].append(cpu)
        samples[f"{stage}_total"].append(end - start)
        for index, (part, a, b, used, *sizes) in enumerate(components):
            require(before <= a <= b <= end and used >= 0, "overlapping measurements")
            label = (
                ("open", "validate", "changes", "check")
                if stage == "control"
                else ("prepare", "insert")
            )[index]
            samples[f"{stage}_{label}"].append(a - before)
            part_label = "recheck" if part == "snapshot" and index else part
            samples[f"{stage}_{part_label}"].append(b - a)
            samples[f"{stage}_{part_label}_cpu"].append(used)
            if part == "kernel":
                require(len(sizes) == 2 and min(sizes) > 0, "missing kernel traffic")
                totals["requested_bytes"] += sizes[0]
                totals["returned_bytes"] += sizes[1]
            else:
                require(not sizes, "unexpected traffic")
            before = b
        samples[f"{stage}_after"].append(end - before)

        if stage == "control":
            (i,) = identity
            entered, committed, sent = commands.pop(i)
            require(
                start // 1000 <= entered <= components[0][1] // 1000
                and before // 1000 <= committed <= sent <= end // 1000,
                "different command",
            )
        else:
            reader, name, first, count = identity
            require(
                type(count) is int and type(first) is int and count > 0 and first > 0,
                "empty transaction",
            )
            if stage in ("select", "hold"):
                require(submitted is not None and 0 < submitted <= start, "worker start")
                samples["worker_wait"].append(start - submitted)
            else:
                require(submitted is None, "unexpected dispatch")
            lanes[reader + "-" + name].append((first, stage, count, submitted, start, end))

    require(not commands and set(lanes) == set(row["lanes"]), "unmeasured lane or command")
    for key, lane in row["lanes"].items():
        next_entry = 1
        offset = 0
        last_end = 0
        pending = 0
        for first, stage, n, submitted, start, end in sorted(lanes[key]):
            require(first == next_entry and last_end <= start, "broken transaction prefix")
            next_entry += n
            if stage in ("select", "hold"):
                require(not pending and last_end <= submitted, "overlapping selections")
                dispatch = submitted
                require(stage != "hold" or n == 1, "non-atomic interruption")
                pending = n if stage == "select" else 0
            else:
                require(pending == n, "different applied batch")
                pending = 0
                entries = lane["rows"][offset : offset + n]
                require(len(entries) == n, "unexpected applications")
                for obs in entries:
                    checked, applied, decision, commit = obs[4:8]
                    require(
                        checked <= dispatch // 1000
                        and last_end // 1000 <= applied <= decision <= start // 1000
                        and end // 1000 <= commit,
                        "different selection or application",
                    )
                    samples["queue_until_dispatch"].append(dispatch - 1000 * checked)
                offset += n
            last_end = end
        # A disconnect marker has no application row and may be the last transaction.
        require(
            not pending and offset == len(lane["rows"]) and next_entry == lane["entries"] + 1,
            "incomplete consumer measurements",
        )
    return totals, samples


def analyze(samples):
    """Pool individual durations, never the per-run percentiles."""
    counts = defaultdict(int)
    times = defaultdict(list)
    for row, spans in samples:
        totals, measurements = samples_for(row, spans)
        for key, value in totals.items():
            counts[key] += value
        for key, values in measurements.items():
            times[key].extend(values)
    return dict(counts=dict(counts), ns={k: distribution(v) for k, v in times.items()})
