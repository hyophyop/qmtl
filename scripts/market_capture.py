"""Opt-in public data collection. Never used by CI or replay."""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import platform
import sqlite3
import subprocess
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic_ns

from qmtl_runtime.market_receiver import Group, Scope
from qmtl_runtime.market_socket import endpoint, stream
from qmtl_runtime.market_stream import Hold, Pick, Route

from .latency_io import digest, wire

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "verification/m10-receiver"
PROTOCOL = ARCHIVE / "protocol.json"


def host() -> dict:
    return dict(
        system=platform.system(),
        release=platform.release(),
        machine=platform.machine(),
        python=platform.python_version(),
        cpus=os.cpu_count(),
        sqlite=sqlite3.sqlite_version,
        affinity=sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
    )


def version() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def result(outcome):
    if outcome is None:
        return "invalid"
    if isinstance(outcome, Pick):
        return "selected"
    if isinstance(outcome, Hold):
        return outcome.reason.value
    return outcome.value


async def capture(protocol, db):
    paths = protocol["subsets"][-1]
    scope = Scope(tuple(protocol["symbols"]), len(paths), protocol["replay"]["ttl_us"], 1)
    begin = None
    stamp = lambda: (monotonic_ns() - begin) // 1000
    owner = Group(scope, db, stamp)
    opened = asyncio.Event()
    full = asyncio.Event()
    output = dict(
        protocol=digest(PROTOCOL.read_bytes()),
        version=version(),
        host=host(),
        endpoint=endpoint(scope.names),
        handshakes_us={},
        disconnected=[],
        frames=[],
    )
    window = protocol["seconds"] * 1_000_000

    async def read(path):
        nonlocal begin
        started = monotonic_ns()
        try:
            async with stream(scope.names) as feed:
                output["handshakes_us"][str(path.connection)] = (monotonic_ns() - started) // 1000
                owner.opened(path)
                if len(owner.active) == len(paths):
                    begin = monotonic_ns() + protocol["warmup_seconds"] * 10**9
                    output["barrier_utc_us"] = (
                        time.time_ns() // 1000 + protocol["warmup_seconds"] * 10**6
                    )
                    opened.set()
                async for packet in feed:
                    if begin is None:
                        continue
                    received = stamp()
                    if received < 0:
                        continue
                    if received >= window or full.is_set():
                        break
                    checked = owner.frame(path, packet, received_us=received)
                    at = checked.checked_us if isinstance(checked, Pick) else stamp()
                    output["frames"].append(
                        [received, path.connection, packet.decode("utf8"), at, result(checked)]
                    )
                    if len(output["frames"]) >= protocol["max_frames"]:
                        full.set()
                        break
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if begin is None or stamp() < 0:
                raise
            output["disconnected"].append([stamp(), path.connection, type(exc).__name__])
            owner.lost(path, "disconnected")

    tasks = []
    async with asyncio.TaskGroup() as group:
        for i in paths:
            tasks.append(group.create_task(read(Route(i, 1))))
        await asyncio.wait_for(opened.wait(), timeout=20)
        print("All routes opened", datetime.now(timezone.utc).isoformat(), flush=True)
        cpu = time.process_time_ns()
        try:
            await asyncio.wait_for(full.wait(), timeout=(window - stamp()) / 1e6)
        except TimeoutError:
            pass
        output["elapsed_us"] = min(window, stamp())
        output["cpu_ns_including_warmup"] = time.process_time_ns() - cpu
        for task in tasks:
            task.cancel()
    output["counters"] = dict(owner.counters)
    return output


def save(path: Path, rows):
    data = gzip.compress(wire(rows), compresslevel=6, mtime=0)
    with path.open("xb") as stream:
        stream.write(data)
    return digest(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.destination.exists():
        parser.error("Use a new file for each observation")
    with closing(sqlite3.connect(":memory:")) as db:
        output = asyncio.run(capture(json.loads(PROTOCOL.read_bytes()), db))
    print(
        json.dumps(
            {
                "frames": len(output["frames"]),
                "hash": save(args.destination, output),
                "disconnects": output["disconnected"],
                "counters": output["counters"],
            }
        )
    )


if __name__ == "__main__":
    main()
