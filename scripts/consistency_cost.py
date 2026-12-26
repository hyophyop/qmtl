"""Alternate identical first-run and two-slot requests across three local builds."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import gzip
from itertools import permutations
import json
from pathlib import Path
import platform
import sys

from .dispatch_cases import case
from .latency_metrics import distribution
from .recording_cost import ROOT, worker

SOURCES = {
    "m7": "fc497900a21e7e6b2b736f8ee44f324ef6ab45ac",
    "checked": "0a0af6f7235c4493f3132626271b81a73727701d",
}
ORDER = list(permutations((*SOURCES, "candidate"))) * 4
MODES = ["pseudo-distributed", "distributed"]


def capture(paths, mode):
    with ExitStack() as scope:
        workers = {
            k: scope.enter_context(worker(path, "consistency_probe.py"))
            for k, path in paths.items()
        }
        versions = {k: run(mode) for k, run in workers.items()}
        samples = [dict(build=k, **workers[k]("time")) for block in ORDER for k in block]
    return dict(versions=versions, samples=samples)


def measures(samples, name, workload):
    label = name + "_" + workload
    actions = ["lookup", "resume", "trace"] * 4 if workload == "single" else ["lookup"] * 8
    times, drain, sizes = [], [], set()
    for sample in samples:
        rows = sample["batches"][label]
        if times and rows[0][1] < previous:
            raise ValueError("replayed or overlapping sample")
        if [row[0] for row in rows] != actions:
            raise ValueError("unexpected request sequence")
        previous = rows[0][1]
        for op, start, finish, tx, rx in rows:
            if not (0 < previous <= start < finish and min(tx, rx) > 0):
                raise ValueError("incomplete request or inconsistent clock")
            times.append(finish - start)
            sizes.add((op, tx, rx))
            previous = finish
        drain.append(previous - rows[0][1])
    return dict(
        call_ns=distribution(times),
        drain_ns=distribution(drain),
        bodies=[list(item) for item in sorted(sizes)],
    )


def summarize(rows):
    _, expected = case("campaign_consistency")
    _, applied = case("application_checkpoint")
    if set(rows["modes"]) != set(MODES):
        raise ValueError("expected both deployment modes")
    summaries = {}
    order = [k for group in ORDER for k in group]
    for mode in MODES:
        table = rows["modes"][mode]
        if [entry["build"] for entry in table["samples"]] != order:
            raise ValueError("missing or reordered blocks")
        versions = table["versions"]
        if set(versions) != set(order) or len({v["revision"] for v in versions.values()}) != 3:
            raise ValueError("expected three distinct builds")
        summaries[mode] = {}
        for key, version in versions.items():
            if key in SOURCES and version["revision"] != SOURCES[key]:
                raise ValueError("wrong comparison source")
            probe = version["volume"]
            if (
                probe["summary"] != expected["balance"] + expected["net_nav"]["flat"]
                or probe["position"] != expected["position"]["seq"]
                or [probe["applied"], probe["ack"]] != applied["successful_retry"]
                or len(probe["checkpoint"]) != (0 if key == "m7" else 2)
                or len(probe["shares"]) != (1 if key == "candidate" else 2)
                or any(len(pair) != 2 or min(pair) <= 0 for pair in probe["shares"])
                or any(size <= 0 for size in probe["checkpoint"])
            ):
                raise ValueError("different work")
            samples = [s for s in table["samples"] if s["build"] == key]
            times = {
                name: {load: measures(samples, name, load) for load in ("single", "burst")}
                for name in ("analysis", "campaign")
            }
            summaries[mode][key] = dict(**version, **times)
    if rows["modes"][MODES[0]]["versions"] != rows["modes"][MODES[1]]["versions"]:
        raise ValueError("mode or build changed comparison")
    return summaries


def verify(folder):
    data = (folder / "raw.json.gz").read_bytes()
    result = summarize(json.loads(gzip.decompress(data)))
    expected = {"sha256": sha256(data).hexdigest(), "results": result}
    if json.loads((folder / "observed.json").read_bytes()) != expected:
        raise ValueError("inconsistent performance report")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--capture", type=Path, nargs=2, metavar=("M7", "CHECKED"))
    args = parser.parse_args()
    folder = args.folder
    if args.capture:
        if folder.exists():
            parser.error("choose a new output directory")
        paths = dict(zip(SOURCES, [p.resolve() for p in args.capture], strict=True), candidate=ROOT)
        raw = dict(platform=platform.platform(), python=sys.version, modes={})
        for mode in MODES:
            raw["modes"][mode] = capture(paths, mode)
            print(mode, "measured", flush=True)
        data = gzip.compress(json.dumps(raw, separators=(",", ":")).encode(), mtime=0)
        result = dict(sha256=sha256(data).hexdigest(), results=summarize(raw))
        folder.mkdir(parents=True)
        (folder / "raw.json.gz").write_bytes(data)
        (folder / "observed.json").write_text(json.dumps(result, indent=2) + "\n")
    for mode, versions in verify(folder).items():
        for name, metrics in versions.items():
            print(mode, name, metrics["volume"])
            for job in ("analysis", "campaign"):
                print(job, metrics[job]["single"]["call_ns"], metrics[job]["burst"]["drain_ns"])


if __name__ == "__main__":
    main()
