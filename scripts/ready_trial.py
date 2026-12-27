"""Compare recording paths on identical releases. Evidence verification is offline."""

from __future__ import annotations

import argparse
import gzip
import json
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from scripts import sdk_check, sdk_overlap
from scripts.dispatch_cases import case
from scripts.latency_inputs import LOAD
from scripts.latency_io import digest, kernel_path
from scripts.ready_report import ARMS, plan, summarize
from scripts.recording_cost import ROOT, worker

SPEC, EXPECTED = case("ready_dispatch")


def now():
    return datetime.now(timezone.utc).isoformat()


def capture(previous, spec=SPEC):
    raw = dict(started=now(), clock=spec["clock"], budgets=LOAD["internal_us"], samples=[])
    with ExitStack() as scope:
        workers = {
            label: scope.enter_context(worker(folder, "ready_probe.py"))
            for label, folder in (("m8", previous), ("current", ROOT))
        }
        raw["versions"] = {k: run(json.dumps(spec)) for k, run in workers.items()}
        for i, slot in enumerate(plan(spec)):
            arm = ARMS[slot.arm]
            request = [slot.name, slot.sink, slot.traffic, arm.batch, arm.detail, arm.sync]
            row = workers[arm.build](json.dumps(request))
            raw["samples"].append(dict(slot=list(slot), **row))
            if (i + 1) % 288 == 0:
                print(now(), i + 1, flush=True)
    raw["finished"] = now()
    return raw


def report(rows):
    recording, sdk = rows["dispatch"], rows["sdk"]
    if sdk["artifact"] != recording["versions"]["current"]["artifact"]:
        raise ValueError("different SDK owner")
    if not recording["samples"] or not sdk["samples"]:
        raise ValueError("missing experiment")
    if sdk["samples"][0]["start"] <= recording["samples"][-1]["verified"]:
        raise ValueError("overlapping comparisons")
    return dict(dispatch=summarize(recording, SPEC, EXPECTED), sdk=sdk_check.check(sdk))


def verify(folder):
    data = (folder / "raw.json.gz").read_bytes()
    stored = json.loads((folder / "observed.json").read_bytes())
    if stored["sha256"] != digest(data):
        raise ValueError("different archive")
    raw = json.loads(gzip.decompress(data))
    result = report(raw)
    if stored["results"] != result:
        raise ValueError("different report")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--capture", type=Path, metavar="M8")
    args = parser.parse_args()
    root = args.folder
    if args.capture:
        if root.exists():
            parser.error("choose a new output folder")
        raw = dict(dispatch=capture(args.capture.resolve()), sdk=sdk_overlap.capture(kernel_path()))
        data = gzip.compress(json.dumps(raw, separators=(",", ":")).encode(), mtime=0)
        root.mkdir(parents=True)
        (root / "raw.json.gz").write_bytes(data)
        stored = dict(sha256=digest(data), results=report(raw))
        (root / "observed.json").write_text(json.dumps(stored, separators=(",", ":")) + "\n")
    results = verify(root)
    for load, arms in results["dispatch"].items():
        for label, sinks in arms.items():
            for sink, group in sinks.items():
                decision = group["decisions"]["required"]
                print(
                    load, label, sink, *(decision[k] for k in ("n", "p50", "p99", "max", "missed"))
                )


if __name__ == "__main__":
    main()
