"""Recompute every published market cohort, stage and denominator from recordings."""

from __future__ import annotations

import argparse
import dataclasses
import gzip
import json
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from .latency_inputs import LOAD
from .latency_io import digest, wire
from .latency_metrics import distribution
from .market_capture import ARCHIVE
from .market_pairs import prepare
from .market_schedule import POLICY, PREFIX, REVISION, build, matrix, releases
from .market_trial import pilot

COMMAND = "12ddb439e17a58f28a20255d9a4bf4d56320a7f479aa30a19f27458ea6eaad26"
LIMIT = LOAD["internal_us"]["none"]
STAGES = ("receive", "select", "apply", "decision", "commit", "record")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check(row, arm, load_name, events, opened, spec):
    schedule = build(arm, load_name, events, opened)
    receivers = 1 if arm.shared else arm.readers
    names = {event.quote.name for event in events}
    require(row["arm"] == dataclasses.asdict(arm) and row["load"] == load_name, "arm or load")
    require(
        row["unavailable"] == schedule.unavailable and row["replacement"] == schedule.replacement,
        "omissions",
    )
    require(0 < row["base"] <= row["through"] <= row["drained"] <= row["finished"], "run timing")
    require(row["cpu_ns"] > 0 and row["ledger_bytes"] > 0, "empty costs")
    require(len(row["groups"]) == arm.shards * receivers, "group count")
    require(
        sum(g["counters"]["bytes"] for g in row["groups"]) == sum(x[-1] for x in row["copies"]),
        "bytes",
    )
    require(all(g["active"] == arm.paths for g in row["groups"]), "reconnect")
    steps = [(s, k) for s in schedule.steps if s.action == "data" for k in range(receivers)]
    first = {}
    for (step, k), (i, path, due, start, end, size) in zip(steps, row["copies"], strict=True):
        require((step.index, step.path, step.due) == (i, path, due), "copy order")
        require(len(events[i].copies[path].raw) == size, "copy bytes")
        require(row["base"] + due <= start <= end <= row["through"], "invalid arrival")
        first.setdefault((k, i), (step.slot, step.generation, start, end))
    if schedule.replacement:
        verify_handover(row, schedule.replacement)
    required = set(range(len(schedule.due))) - set(schedule.unavailable)
    expected = {user + "-" + name for name in names for user in "AB"[: arm.readers]}
    require(set(row["lanes"]) == expected, "reader identity")
    decisions = {}
    for key, lane in row["lanes"].items():
        user, name = key.split("-")
        receiver = 0 if arm.shared or user == "A" else 1
        require(lane["peak"] > 0 and lane["backlog"] == lane["skipped"] == 0, "pending or overflow")
        require(
            len(lane["seal"]) == 64 and lane["entries"] >= 2 * len(lane["rows"]), "short evidence"
        )
        sequence = sorted(i for i in required if events[i].quote.name == name)
        require(
            [d[0] for d in lane["rows"]] == sequence, "missing, reordered or repeated decisions"
        )
        for number, obs in enumerate(lane["rows"], 1):
            i, path, gen, recv, at, apply, done, committed, sent, order, result, size = obs
            winner = first[receiver, i]
            require((path, gen, recv) == winner[:3] and at <= winner[3], "wrong first path")
            require(
                recv <= at <= apply <= done <= committed <= sent <= row["drained"], "decision order"
            )
            q = events[i].quote
            # Independent exact comparison, without invoking the runtime decision.
            bid, ask = Fraction(q.bid), Fraction(q.ask)
            wide = 10_000 * (ask - bid) >= spec["minimum_bps"] * bid
            value = "expired" if apply >= recv + spec["ttl_us"] else "wide" if wide else "narrow"
            require(order == number and value == result, "different decision")
            require(size == len(wire([user, name, q.update, value, order])) + 1, "file bytes")
            decisions[user, i] = sent
    control = row["recording"]
    require(control["payload"] == COMMAND, "different recording command")
    required_commands = required & set(range(0, len(schedule.due), 20))
    require(
        sorted(i for i, *_ in control["rows"]) == sorted(required_commands),
        "missing or repeated control",
    )
    for i, start, recorded, end, size, cpu in control["rows"]:
        require(decisions["A", i] <= start <= recorded <= end <= row["finished"], "recording order")
        require(size == 331 and cpu > 0, "command bytes or cost")


def verify_handover(row, change):
    receipts = {(i, path): end for i, path, _, _, end, _ in row["copies"] if i < PREFIX}
    window = row["handoff"]
    require(
        len(receipts) == PREFIX * 2 and max(receipts.values()) <= window["score_start"],
        "rotation looks ahead",
    )
    require(
        row["base"] + change["decision_us"] <= window["score_start"] <= window["retired"]
        and window["retired"] + change["open_us"] <= window["opened"],
        "handover too soon",
    )
    require(
        all(
            received >= window["opened"]
            for _, path, _, received, _, _ in row["copies"]
            if path == 3
        ),
        "premature replacement frame",
    )
    require(
        all(not g["counters"].get("retired") for g in row["groups"]), "scheduled a retired route"
    )


def valid_run(run, events, opened, spec, sha, hot, kind):
    require(run["source"] == sha and run["mode"] == kind, "different source or mode")
    require(len(run["artifact"]) == 64 and len(run["version"]) == 40, "unidentified build")
    if kind == "matrix":
        require(run["policy"] == digest(REVISION.read_bytes()), "different replay policy")
    expected = pilot() if kind == "pilot" else matrix(spec)
    for (repeat, name, arm), row in zip(expected, run["samples"], strict=True):
        require(repeat == row["repeat"], "repeat order")
        check(row, arm, name, hot if name == "hotspot" else events, opened, spec)


def observations(row, user="A"):
    due = releases(row["load"])
    return {
        obs[0]: [t - row["base"] - due[obs[0]] for t in obs[3:9]]
        for key, lane in row["lanes"].items()
        if key.startswith(user + "-")
        for obs in lane["rows"]
    }


def costs(rows):
    timeline = defaultdict(list)
    by_market = defaultdict(list)
    queue = defaultdict(list)
    bursts = defaultdict(list)
    peaks = defaultdict(int)
    scheduled_controls = 0
    commands = []
    total = unavailable = late = command_total = missed = 0
    peak = 0
    emitted = expired = payload = outgoing = 0
    for row in rows:
        due = releases(row["load"])
        readers = row["arm"]["readers"]
        unavailable += len(row["unavailable"]) * readers
        total += len(due) * readers
        if row["replacement"]:
            window = row["handoff"]
            timeline["score"].append(window["retired"] - window["score_start"])
            timeline["offline"].append(window["opened"] - window["retired"])
        for _, _, scheduled, received, checked, _ in row["copies"]:
            timeline["release_jitter"].append(received - row["base"] - scheduled)
            timeline["frame"].append(checked - received)
        for name, lane in row["lanes"].items():
            peak = max(peak, lane["peak"])
            peaks[name] = max(peaks[name], lane["peak"])
            if row["load"] in ("burst", "hotspot"):
                # Last file record of the simultaneous prefix relative to the
                # return to normal pacing. This differs from the final flush.
                simultaneous = LOAD["burst"]["simultaneous"]
                end_burst = max(o[8] for o in lane["rows"] if o[0] < simultaneous)
                bursts[name].append(max(0, end_burst - row["base"] - due[simultaneous]))
            for obs in lane["rows"]:
                i = obs[0]
                base = row["base"] + due[i]
                start = base
                for key, t in zip(STAGES, obs[3:9], strict=True):
                    timeline[key].append(t - base)
                    timeline["step_" + key].append(t - start)
                    start = t
                by_market[name].append(start - base)
                queue[name].append(obs[5] - obs[4])
                late += start - base > LIMIT
                expired += obs[10] == "expired"
                emitted += 1
                payload += obs[-1]
        a = observations(row)
        scheduled_controls += len(range(0, len(due), 20))
        command_total += len(set(range(0, len(due), 20)) - set(row["unavailable"]))
        for i, start, committed, end, size, _ in row["recording"]["rows"]:
            origin = row["base"] + due[i]
            commands.append(end - origin)
            missed += end - origin > LOAD["internal_us"]["new"]
            outgoing += size
            timeline["control_wait"].append(start - origin - a[i][-1])
            timeline["control_journal"].append(committed - start)
            timeline["control_write"].append(end - committed)
    return dict(
        runs=len(rows),
        scheduled=total,
        unavailable=unavailable,
        required=total - unavailable,
        emitted=emitted,
        omitted=total - unavailable - emitted,
        repeated=0,
        expired=expired,
        late=late,
        queue_peak=peak,
        queue_end=sum(l["backlog"] for r in rows for l in r["lanes"].values()),
        capacity_misses=sum(v > LOAD["queue_wait_us"] for v in timeline["step_apply"]),
        drain_us=distribution(r["drained"] - r["through"] for r in rows),
        recovery_misses=sum(t > LOAD["recovery_us"] for times in bursts.values() for t in times),
        late_decision=sum(t > LIMIT for t in timeline["decision"]),
        total_us=sum(r["finished"] - r["base"] for r in rows),
        host_cpu_ns=sum(r["cpu_ns"] for r in rows),
        dispositions={
            reason: sum(group["counters"].get(reason, 0) for r in rows for group in r["groups"])
            for reason in ("selected", "duplicate", "stale", "retired", "disconnects", "invalid")
        },
        frames=sum(len(r["copies"]) for r in rows),
        application_bytes=sum(f[-1] for r in rows for f in r["copies"]),
        journal_body_bytes=sum(r["ledger_bytes"] for r in rows),
        decision_bytes=payload,
        us={k: distribution(v) for k, v in timeline.items()},
        by_market={
            name: dict(
                record_us=distribution(v),
                wait_us=distribution(queue[name]),
                late=sum(t > LIMIT for t in v),
                peak=peaks[name],
                burst_recovery_us=bursts[name],
            )
            for name, v in by_market.items()
        },
        control=dict(
            scheduled=scheduled_controls,
            unavailable=scheduled_controls - command_total,
            required=command_total,
            emitted=len(commands),
            late=missed,
            bytes=outgoing,
            record_us=distribution(commands),
        ),
    )


def compare(left, right, user="A"):
    gains = []
    command_gains = []
    first_later = first_miss = None
    for trial, (a, b) in enumerate(zip(left, right, strict=True)):
        lhs, rhs = observations(a, user), observations(b, user)
        for i in sorted(lhs.keys() & rhs.keys()):
            gains.append(lhs[i][-1] - rhs[i][-1])
            if gains[-1] >= 0:
                continue
            stage = next(k for k, x, y in zip(STAGES, lhs[i], rhs[i], strict=True) if y > x)
            witness = dict(
                trial=trial,
                repeat=a["repeat"],
                index=i,
                first_later=stage,
                reference_us=lhs[i],
                candidate_us=rhs[i],
            )
            if first_later is None:
                first_later = witness
            if first_miss is None and lhs[i][-1] <= LIMIT < rhs[i][-1]:
                first_miss = witness
        if user != "A":
            continue
        controls = {i: end - a["base"] for i, _, _, end, _, _ in a["recording"]["rows"]}
        for i, _, _, end, _, _ in b["recording"]["rows"]:
            if i in controls:
                command_gains.append(controls[i] - (end - b["base"]))
    return dict(
        record_gain_us=distribution(gains),
        earlier=sum(x > 0 for x in gains),
        later=sum(x < 0 for x in gains),
        first_later=first_later,
        first_new_late=first_miss,
        command_gain_us=distribution(command_gains),
        command_earlier=sum(x > 0 for x in command_gains),
    )


def groups(samples):
    result = defaultdict(list)
    for r in samples:
        result[r["load"] + "-" + r["arm"]["name"]].append(r)
    return result


def processing(run):
    rows = groups(run["samples"])
    comparisons = {"hotspot-4-shards": compare(rows["hotspot-4"], rows["hotspot-shards"])}
    for load_name in ("normal", "burst", "disconnect"):
        candidates = [("1", "2"), ("1", "4"), ("1", "8")]
        if load_name != "disconnect":
            candidates.extend([("4", "shards"), ("split", "shared"), ("2", "replace")])
        for left, right in candidates:
            cohorts = rows[f"{load_name}-{left}"], rows[f"{load_name}-{right}"]
            key = f"{load_name}-{left}-{right}"
            comparisons[key] = compare(*cohorts)
            if right == "shared":
                comparisons[key + "-B"] = compare(*cohorts, user="B")
    return dict(
        version=run["version"],
        artifact=run["artifact"],
        host=run["host"],
        started=run["started"],
        finished=run["finished"],
        cohorts={k: costs(v) for k, v in rows.items()},
        comparisons=comparisons,
    )


def improvements(runs):
    order = [key for key, _ in runs]
    samples = defaultdict(list)
    versions = {}
    for label, run in runs:
        version = run["version"], run["artifact"]
        require(version == versions.setdefault(label, version), "mixed candidate")
        samples[label].extend(run["samples"])
    grouped = {k: groups(v) for k, v in samples.items()}
    before = grouped["initial"]
    after = grouped["writer"]
    return dict(
        order=order,
        versions={k: list(v) for k, v in versions.items()},
        candidates={
            label: {key: costs(rows) for key, rows in cells.items()}
            for label, cells in grouped.items()
        },
        comparisons={name: compare(before[name], after[name]) for name in before},
    )


def inspect_public(folder):
    actual, rows, hot, opens, spec = prepare(folder / "public.json.gz", POLICY["hotspot"])
    require(
        actual == json.loads((folder / "public.json").read_bytes()), "public observations changed"
    )
    return rows, opens, spec, actual["sha256"], hot


def read_archive(path):
    raw = path.read_bytes()
    return digest(raw), json.loads(gzip.decompress(raw))


def calculate(folder):
    reference = inspect_public(folder)
    hill_hash, hill = read_archive(folder / "iterations.json.gz")
    for _, run in hill:
        valid_run(run, *reference, "pilot")
    raw_hash, run = read_archive(folder / "processing.json.gz")
    valid_run(run, *reference, "matrix")
    require(all(candidate["host"] == run["host"] for _, candidate in hill), "different host")
    result = {
        "sha256": dict(iterations=hill_hash, processing=raw_hash, policy=run["policy"]),
        "iterations": improvements(hill),
        "matrix": processing(run),
    }
    # Never pool timing samples taken while a second build was using the machine.
    for label in ("concurrent", "confirmation"):
        source = folder / f"{label}.json.gz"
        if source.is_file():
            seal, repeat = read_archive(source)
            valid_run(repeat, *reference, "matrix")
            require(repeat["host"] == run["host"], "different replay host")
            result["sha256"][label] = seal
            result[label] = processing(repeat)
    return result


def verify(folder=ARCHIVE):
    actual = calculate(folder)
    require(actual == json.loads((folder / "observed.json").read_bytes()), "different observations")
    return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--folder", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.write:
        result = calculate(args.folder)
        with (args.folder / "observed.json").open("x") as f:
            json.dump(result, f, indent=2, sort_keys=True)
            f.write("\n")
    else:
        result = verify(args.folder)
    print(result["sha256"])


if __name__ == "__main__":
    main()
