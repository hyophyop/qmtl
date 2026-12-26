"""Collect or recheck the additional paired SDK and dispatch observations for M7."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

from . import action_report, recording_cost, study_cost

PAIRS = 8


def session_projects(observation: dict) -> set[str]:
    projects = set()
    for build in recording_cost.BUILDS:
        reports = observation["volumes"][build]["chain"].values()
        identities = {v["receipt"]["project"] for v in reports}
        if len(identities) != 1 or projects & identities:
            raise ValueError("expected a distinct project per build")
        projects.update(identities)
    return projects


def repeated_studies(sessions: list[dict], cost: dict, initial: dict):
    """Reconstruct the eight additional session pairs separately from the first comparison."""
    if len(sessions) != PAIRS:
        raise ValueError("expected eight independent starts per build")
    artifacts = {build: cost[build]["artifact"] for build in recording_cost.BUILDS}
    timings = {build: [] for build in artifacts}
    last = initial["blocks"][-1]["times"][-1][1]
    projects = session_projects(initial)
    pairs = []

    def measurements(group):
        return {key: group[key] for key in ("call_ns", "drain_ns")} | group["operations"]

    for raw in sessions:
        recording_cost.validate(raw)
        pair = study_cost.compare(raw, artifacts, recording_cost.SPEC["order"])
        if raw["blocks"][0]["times"][0][0] <= last:
            raise ValueError("reused or out-of-order observation")
        fresh = session_projects(raw)
        if projects & fresh:
            raise ValueError("reused project")
        projects.update(fresh)
        last = raw["blocks"][-1]["times"][-1][1]
        for build in artifacts:
            for link in ("body", "admissions"):
                if pair[build][link] != cost["study"][build][link]:
                    raise ValueError("changed study traffic")
        pairs.append({build: measurements(pair[build]) for build in artifacts})
        for block in raw["blocks"]:
            timings[block["build"]].append(block["times"])

    pooled = {build: measurements(study_cost.metrics(rows)) for build, rows in timings.items()}
    return comparison(sessions, pairs, pooled)


def comparison(sessions, pairs, pooled):
    """Compare matched pairs and pooled samples without averaging quantiles."""
    loads = [block["load"][0] for raw in sessions for block in raw["blocks"]]
    return dict(
        sessions=len(sessions),
        load=[min(loads), max(loads)],
        intervals={
            metric: dict(
                base=pooled["base"][metric],
                candidate=pooled["candidate"][metric],
                lower={
                    q: sum(p["candidate"][metric][q] < p["base"][metric][q] for p in pairs)
                    for q in ("p50", "p99")
                },
            )
            for metric in pooled["base"]
        },
    )


def repeated_recordings(sessions: list[dict], cost: dict, initial: dict):
    """Replay the action checks for each pair, then pool the original timestamps."""
    if len(sessions) != PAIRS:
        raise ValueError("expected eight additional recording pairs")
    samples = {build: [] for build in recording_cost.BUILDS}
    first = initial["blocks"][0]["timing"]
    last = initial["blocks"][-1]["timing"]["samples"][-1][-2]
    pairs = []
    for raw in sessions:
        recording_cost.validate(raw)
        pair = recording_cost.recording(raw)
        blocks = raw["blocks"]
        if blocks[0]["timing"]["samples"][0][2] <= last:
            raise ValueError("reused or out-of-order recording")
        last = blocks[-1]["timing"]["samples"][-1][-2]
        if (
            pair["environment"] != cost["environment"]
            or blocks[0]["timing"]["cases"] != first["cases"]
        ):
            raise ValueError("changed recording conditions")
        for build in samples:
            for key in ("revision", "kernel", "artifact", "pipe", "commands", "emitted"):
                if pair[build][key] != cost[build][key]:
                    raise ValueError(f"changed recording {key}")
        pairs.append(pair)
        for block in blocks:
            samples[block["build"]].extend(block["timing"]["samples"])

    pooled, required = {}, {}
    runs = 2 * recording_cost.SPEC["cycles"] * len(sessions)
    for build, rows in samples.items():
        times = recording_cost.times(rows)
        pooled[build] = {k: times[k] for k in ("event_ns", "drain_ns", "verified_ns")}
        reports = action_report.report(dict(first, samples=rows, runs=runs))
        required[build] = {sink: r["populations"]["required"] for sink, r in reports.items()}
    return dict(comparison(sessions, pairs, pooled), required=required)


def read(path: Path):
    return json.loads(gzip.decompress(path.read_bytes()))


def comparisons(folder: Path, cost: dict, *, base: Path | None = None):
    """Only --base collects new observations. A finished series is never overwritten."""
    initial = read(folder / "raw.json.gz")

    def series(name, archive, check):
        path = folder / archive
        if base is not None and not path.exists():
            samples = [recording_cost.capture(base, f"{name}_probe.py") for _ in range(PAIRS)]
            check(samples, cost, initial[name])
            data = gzip.compress(json.dumps(samples, separators=(",", ":")).encode(), mtime=0)
            with path.open("xb") as stream:
                stream.write(data)
        return check(read(path), cost, initial[name])

    return dict(
        followup=series("study", "repeat.json.gz", repeated_studies),
        dispatch=series("recording", "dispatch.json.gz", repeated_recordings),
    )


def main():
    if not __debug__:
        raise SystemExit("checks require assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="directory from scripts.recording_cost")
    parser.add_argument("--base", type=Path, help="collect missing series against this baseline")
    args = parser.parse_args()
    cost = recording_cost.verify(args.folder)
    reports = comparisons(args.folder, cost, base=args.base)
    print(json.dumps(reports, sort_keys=True))


if __name__ == "__main__":
    main()
