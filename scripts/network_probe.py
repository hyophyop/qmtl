"""Repeat the M10 workload in fresh processes with or without detailed timing."""

from __future__ import annotations

import argparse
import asyncio
import json
import resource
import subprocess
import sys
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic_ns, process_time_ns

from qmtl_runtime.artifact import artifact

from .latency_io import digest, kernel_path, wire
from .market_capture import ARCHIVE, host, save, version
from .market_report import check, inspect_public
from .market_schedule import REVISION, Arm
from .market_trial import trial
from .network_baseline import OUTPUT
from .network_meter import detail
from .network_options import OPTIONS, effects
from .network_spans import samples_for

PROTOCOL = OUTPUT.parent / "protocol.json"


ADOPTION = OUTPUT.parent / "adoption.json"
CHOICES = {option.name: option for option in OPTIONS}


def plan(options=False):
    for repeat in range(3):
        for i, (load, arm) in enumerate(
            (
                ("normal", Arm("4", 4)),
                ("burst", Arm("4", 4)),
                ("burst", Arm("shared", 4, readers=2)),
                ("hotspot", Arm("4", 4)),
                ("disconnect", Arm("1", 1)),
            )
        ):
            methods = ("plain", "timed")
            if options:
                methods = tuple(CHOICES)
                offset = (repeat * 3 + i * 2) % len(methods)
                methods = methods[offset:] + methods[:offset]
            for method in methods[::-1] if (repeat + i) % 2 else methods:
                yield repeat, load, arm, method


def child_cpu():
    child = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round(1e9 * (child.ru_stime + child.ru_utime))


def measure(number, options=False):
    repeat, load, arm, method = tuple(plan(options))[number]
    events, opened, spec, source, hot = inspect_public(ARCHIVE)
    tape = hot if load == "hotspot" else events
    own = process_time_ns()
    children = child_cpu()
    begin = monotonic_ns()
    if options:
        logs = []
        with effects(CHOICES[method]) as (controls, ready):
            row = asyncio.run(trial(load, arm, tape, opened, spec, controls=controls))
    else:
        with detail() if method == "timed" else nullcontext([]) as logs:
            row = asyncio.run(trial(load, arm, tape, opened, spec))
    end = monotonic_ns()
    total = process_time_ns() - own
    kernels = child_cpu() - children
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    row.update(repeat=repeat)
    check(row, arm, load, tape, opened, spec)
    if method == "timed":
        samples_for(row, logs)
    costs = dict()
    if options:
        costs.update(
            ready=ready.summary() if ready else None,
            setup_ns=row["base"] * 1000 - begin,
            close_ns=end - row["finished"] * 1000,
        )
    return dict(
        **costs,
        row=row,
        source=source,
        method=method,
        spans=logs,
        whole_ns=end - begin,
        owner_cpu_ns=total,
        children_cpu_ns=kernels,
        peak_bytes=peak if sys.platform == "darwin" else peak * 1024,
    )


def capture_meta(study: Path, destination: Path):
    if destination.exists() or subprocess.check_output(["git", "status", "--porcelain"]):
        raise ValueError("Capture from a clean revision to a new path")
    return dict(
        version=version(),
        artifact=artifact(kernel_path()),
        host=host(),
        protocol=digest(REVISION.read_bytes()),
        study=digest(study.read_bytes()),
        started=datetime.now(timezone.utc).isoformat(),
    )


def finish(meta):
    if version() != meta["version"] or subprocess.check_output(["git", "status", "--porcelain"]):
        raise ValueError("checkout changed during observation")
    return dict(**meta, finished=datetime.now(timezone.utc).isoformat())


def capture(destination: Path, options=False):
    meta = capture_meta(ADOPTION if options else PROTOCOL, destination)
    observations = []
    for i, (repeat, load, arm, method) in enumerate(plan(options)):
        command = [sys.executable, "-m", "scripts.network_probe", "--one", str(i)]
        if options:
            command.append("--options")
        result = json.loads(subprocess.check_output(command, timeout=150))
        observations.append(result)
        print(i, repeat, load, arm.name, method, round(result["whole_ns"] / 1e6, 3), flush=True)
    print(save(destination, dict(**finish(meta), samples=observations)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--options", action="store_true", help="Compare individual and combined candidate changes"
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--one", type=int, help=argparse.SUPPRESS)
    action.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.one is not None:
        if not 0 <= args.one < len(tuple(plan(args.options))):
            parser.error("Unknown cell")
        sys.stdout.buffer.write(wire(measure(args.one, args.options)))
    else:
        capture(args.out, args.options)


if __name__ == "__main__":
    main()
