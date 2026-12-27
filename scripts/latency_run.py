"""Run one fixed local suite into a new directory. Never open a venue connection."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import platform
import subprocess

from .build_identity import compiler_metadata
from .latency_check import compare
from .latency_inputs import LOAD, actions, b1, burst, control, market, normal, operation, quotes_at
from .latency_io import declarations, digest, invoke, kernel_path, wire


def cases(group, captures):
    if group == "review":
        from .market_cases import trials
        yield from trials()
    elif group == "market":
        for channel in ("book_ticker", "quotes"):
            for venue in (0, 1):
                tape = market(captures / f"peak.{channel}.{venue}")
                yield tape.name, tape, "python", {}
    elif group == "operation":
        # Symmetric order on both sides of each SDK switch.
        for i, sdk in enumerate(("python", "rust", "rust", "python")):
            for extension in (False, True) if i % 2 == 0 else (True, False):
                tape = operation(extension)
                yield f"{i}-{tape.name}", tape, sdk, {}
    elif group == "placement":
        tape = normal(1200)
        # 75 consecutive 800ms windows of 16 rows. Window 1 is warmup.
        # Windows 2..65 inform selection and 66..75 are for realization.
        for plan in ("LL", "II", "IL", "LI", "one"):
            yield plan, tape, "rust", dict(layout=plan)
    elif group == "normal":
        for name, sdk, options in [
            ("ingress", "fixture", dict(layout="ingress")),
            ("direct", "fixture", {}),
            ("python", "python", {}),
            ("rust", "rust", {}),
            ("explicit", "python", dict(force=True)),
            ("full", "python", dict(evaluation="reference")),
            ("queue", "python", dict(mode="queue")),
            ("ring", "python", dict(mode="ring")),
            ("socket", "python", dict(local_socket=True)),
            ("flush", "python", dict(local_socket=True, sync=True)),
        ]:
            yield name, normal(), sdk, options
        yield "control", control(), "python", {}
        yield "b1", b1(), "rust", dict(local_socket=True)
    elif group == "stress":
        stalls = LOAD["stalls_us"]
        for name, changes in [
            ("base", []),
            ("slow", [[0, 0, stalls["slow_strategy"], 0, 0]]),
            ("send", [[0, 0, 0, 0, stalls["dispatch"]]]),
            ("log", [[0, 0, 0, stalls["consumer"], 0]]),
            ("joint", [[0, 0, stalls["slow_strategy"], 0, stalls["dispatch"]]]),
        ]:
            yield name, normal(40), "python", dict(stalls=changes)
        for mode in ("direct", "ring", "queue"):
            for delay in (0, stalls["consumer"]):
                yield (
                    f"{mode}-{delay}",
                    burst(),
                    "python",
                    dict(mode=mode, stalls=[[0, delay, 0, 0, 0]]),
                )
        for name, options in [
            ("commands", {}),
            ("socket", dict(local_socket=True)),
            ("flush", dict(local_socket=True, sync=True)),
        ]:
            yield name, actions(), "rust", options
        yield "reject", quotes_at("reject", [i * 1_000_000 for i in range(500)], capacity=0), "rust", {}
    else:
        raise ValueError(group)


def compressed(path, obj):
    data = gzip.compress(wire(obj) + b"\n", compresslevel=6, mtime=0)
    with path.open("xb") as output:
        output.write(data)
    return digest(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--installed", type=Path, help="Strategy programs from the product review")
    parser.add_argument("--groups", nargs="+", default=["normal", "stress", "market", "placement"])
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if "market" in args.groups and not args.capture:
        parser.error("original market capture required")
    if "review" in args.groups and (not args.installed or args.groups != ["review"] or args.reverse):
        parser.error("review requires only --groups review and --installed <package root>")
    record(args.directory, args.groups, args.installed, args.capture, args.reverse)


def record(root: Path, groups: list[str], installed: Path | None, capture=None, reverse=False):
    root.mkdir(parents=True, exist_ok=False)
    review = groups == ["review"]
    if review:
        (kernel,) = (installed / "env/lib").glob("python*/site-packages/qmtl_runtime/_bin/qmtl-kernel")
    else:
        kernel = kernel_path()
    sdks = declarations(installed, package=review)

    def read(*cmd):
        return subprocess.check_output(cmd, text=True).strip()

    metadata = {
        "load_average": list(os.getloadavg()),
        "utc": datetime.now(timezone.utc).isoformat(),
        "revision": read("git", "rev-parse", "HEAD"),
        **compiler_metadata(kernel),
        "machine": platform.machine(),
        "os": platform.system(),
        "release": platform.release(),
        "cpu": read("sysctl", "-n", "machdep.cpu.brand_string")
        if platform.system() == "Darwin"
        else platform.processor(),
        "affinity": "OS default",
        "rts": ["-T", "-N2"],
        "kernel": digest(kernel.read_bytes()),
        "sdk": {name: cost for name, (_, cost) in sdks.items()},
        "units": "ns",
        "load": LOAD,
        "rates_ns": {"cpu_ns": 1, "network_byte": 10, "memory_MB_s": 1000, "storage_byte": 5},
        "window_inputs": 16,
        "training": [1, 65],
        "future": [65, 75],
        "K": [4, 16, 64],
        "residence": 2,
        "margin_ns": 30000,
        "fraction": [1, 5],
        "groups": groups,
        "reverse": reverse,
        "cases": {},
    }

    if review:
        from .market_cases import DATA
        metadata["review"] = DATA["load"]

    def checkpoint():
        temp = root / "pending"
        temp.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
        temp.replace(root / "manifest.json")

    checkpoint()
    for group in groups:
        runs = cases(group, capture)
        for name, tape, sdk, options in reversed(list(runs)) if reverse else runs:
            key = f"{group}-{name}"
            use_socket = options.pop("local_socket", False)
            spec = tape.spec(sdks[sdk][0], **options)
            if digest(kernel.read_bytes()) != metadata["kernel"]:
                raise ValueError("artifact changed during matched trial")
            raw = invoke(kernel, spec, local_socket=use_socket)
            mismatch = compare(tape, spec, raw)
            if mismatch:
                (root / (key + ".failure.json")).write_bytes(wire(asdict(mismatch)) + b"\n")
                raise ValueError(f"{key} first mismatch at {mismatch.input} {mismatch.rule}")
            # Captured prices are reproducible from the original public input.
            # Keep only timing columns and hashes outside that data directory.
            packed = {
                "header": raw.header,
                "samples": raw.samples,
                "footer": raw.footer,
                "cost": raw.costs,
                "expected": sorted(tape.required.items()),
                "commands": raw.commands,
                "definition": tape.definition,
                "quotes": [i for i, x in enumerate(tape.data["events"]) if x["type"] == "quote"],
                "blocked": [
                    [p["input"], p["consumer"], f["blocked"]]
                    for p in raw.proof
                    for f in p["frames"]
                    if "blocked" in f
                ],
                "first_difference": None,
            }
            if review:
                packed["proof"] = raw.proof
            sealed = compressed(root / f"{key}.json.gz", packed)
            metadata["cases"][key] = dict(
                sha256=sealed,
                name=tape.name,
                sdk=sdk,
                options=options,
                socket=use_socket,
                inputs=len(raw.samples),
                commands=len(raw.commands),
                proof=raw.costs["proof_digest"],
                arrival_ns=spec["schedule_ns"][-1],
                positions=raw.footer["runtime"],
            )
            checkpoint()
            print(key, len(raw.samples), len(raw.commands), raw.costs["proof_digest"][:12], flush=True)


if __name__ == "__main__":
    main()
