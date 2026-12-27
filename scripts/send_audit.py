"""Check the complete M12 schedule, command manifests and transport accounting."""

from __future__ import annotations

import gzip
import json
import struct
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from .dispatch_cases import case
from .latency_io import digest, wire
from .market_report import require
from .send_trial import LIMITS, PROTOCOL, Case, schedule


@lru_cache
def expected(n: int, market: str):
    """Independent control. Never derive expected commands from successful sends."""
    records = []
    frames = []
    scope = ["W1", "B1", "cash", market]
    for k in range(n * 3):
        group, i = divmod(k, n)
        cancel = group == 1
        command = "OCR"[group] + str(i)
        target = ("R" if group == 2 else "O") + str(i)
        version = (2 * i + 2, 2 * n + i + 1, 3 * n + 2 * i + 2)[group]
        held = (i + 1, n, n + i + 1)[group]
        cmd = dict(
            id=command,
            order=target,
            version=version,
            action="cancel" if cancel else "new",
            price=None if cancel else 10 + i,
            quantity=None if cancel else 1,
        )
        order = dict(
            id=target,
            scope=scope,
            price=10 + i,
            quantity=1,
            filled=0,
            reserved=1,
            status="cancelling" if cancel else "uncertain",
            pending=command,
        )
        identity = digest(wire([cmd, scope, 1]))
        records.append(
            dict(command=cmd, digest=identity, order=order, epoch=1, reserved=held, consumed=True)
        )
        frames.append(
            struct.pack(
                ">4sB3xqQQQQ32s",
                b"QMT1",
                3 if cancel else 1,
                0 if cancel else 10 + i,
                0 if cancel else 1,
                version,
                1,
                1,
                bytes.fromhex(identity),
            )
        )
    return records, frames


def check_window(sample, spec):
    windows = sample["warm"]
    require(
        len(windows) == (0 if spec.warm == "off" else 1 + int(spec.fault == "switch")),
        "unexpected warmup",
    )
    warmed = set()
    generations = dict.fromkeys("0123", 1)
    retired = []
    for phase, window in enumerate(windows):
        if phase:
            generations["0"] += 1
        reads = window["reads"]
        require(0 < window["cpu_ns"] and window["wall_ns"] > 0, "warmup costs")
        if spec.warm.startswith("observe"):
            require(not reads, "observer sent reads")
        require(len(reads) <= 2 * int(spec.warm[-1]), "extra reads")
        for i, probe in enumerate(reads):
            require(probe["started_us"] + LIMITS["lead_us"] < window["signal"], "late read")
            name = probe["connection"]
            require(
                name in generations and probe["generation"] == generations[name],
                "wrong warm generation",
            )
            if spec.split:
                require(int(name) // 2 == i % 2, "read used wrong lane")
            if probe["response_bytes"] == 3:
                require(probe["request_bytes"] == 12, "short read")
                warmed.add((name, probe["generation"]))
            else:
                require(spec.fault == "failed_read" and i == len(reads) - 1, "warm failure")
                retired.append((name, generations[name]))
                generations[name] += 1
    if not windows and spec.fault == "switch":
        generations["0"] += 1
    return warmed, generations, retired


def verify(sample, spec: Case):
    require(sample["case"] == asdict(spec), "different schedule")
    n = spec.levels
    signal, refresh = sample["signal_ns"], sample["refresh_ns"]
    require(signal > 0 and refresh - signal == 10_000_000 * n, "different stimulus")
    require(bool(sample["switched_ns"]) == (spec.fault == "switch"), "missing switch")
    require(
        sample["return_ns"] + sample["reconcile_ns"] + sample["close_ns"] == sample["wall_ns"],
        "unexplained cost",
    )
    require(
        all(
            sample[k] > 0
            for k in ("cpu_ns", "kernel_cpu_ns", "peak_bytes", "recorded_bytes", "storage")
        ),
        "empty resources",
    )
    records, frames = expected(n, spec.market)
    require(sample["manifest"] == digest(wire(records)), "different command manifest")
    require(
        sample["logical_bytes"] == sum(len(wire(r)) for r in records), "different logical bytes"
    )
    warmed, generations, retired = check_window(sample, spec)
    interrupted = spec.fault == "interrupt"
    stalled = spec.fault == "stall"
    require(sample["held"] == n + int(interrupted), "lost uncertain cancel")
    require(
        len(sample["recovered"])
        == len(retired) + int(stalled or interrupted)
        <= LIMITS["reconnects"],
        "recovery budget",
    )
    rows = sample["rows"]
    require(len(rows) == 3 * n, "missing command")
    received = bytearray()
    used = set()
    released = {}
    previous = 0
    for k, (row, control, frame) in enumerate(zip(rows, records, frames, strict=True)):
        require(
            row["id"] == control["command"]["id"] and row["hash"] == control["digest"],
            "command identity",
        )
        require(row["held"] == control["reserved"], "early release")
        require(row["phase"] == ("open", "cancel", "replace")[k // n], "phase")
        name = row["link"]
        require(
            name in generations and row["generation"] == generations[name],
            "connection identity",
        )
        if spec.split:
            require((int(name) > 1) == (k // n == 1), "wrong lane")
        if spec.selection == "off":
            require(row["candidate"] is None, "selector active")
        expected_link = (
            (row["candidate"] or row["baseline"]) if spec.selection == "apply" else row["baseline"]
        )
        require(name == expected_link, "unexpected selection")
        require(
            0 <= row["outstanding"] <= 4 and row["probes"] >= 1 and row["selector_ns"] > 0,
            "slot accounting",
        )
        path = (name, row["generation"])
        require(
            row["warmed"] == (path in warmed) and row["reused"] == (path in used),
            "wrong physical reuse",
        )
        missing = interrupted and k == n
        timeout = stalled and k == n
        end = "complete"
        if missing:
            end = "error"
        elif timeout:
            end = "timeout"
        require(row["end"] == end, "termination")
        require(row["written"] == (0 if missing else 80), "write count")
        checkpoints = ["begin_ns", "reserved_ns", "selected_ns", "committed_ns"]
        transfer = ["first_ns", "last_ns", "peer_ns"]
        if missing:
            require(all(row[key] is None for key in transfer), "false arrival")
        else:
            checkpoints += transfer
            received.extend(frame)
            used.add(path)
        times = [row[key] for key in checkpoints + ["returned_ns"]]
        require(
            all(type(t) is int and t >= 0 for t in times) and times == sorted(times),
            "noncausal timing",
        )
        due = signal if k < n else refresh
        selected = due + row["selected_ns"]
        require(selected >= released.get(name, 0), "premature slot reuse")
        other = sum(t > selected for t in released.values())
        require(row["outstanding"] == other + int(not missing), "lost or leaked slot")
        if missing or timeout:
            retired.append(path)
            generations[name] += 1
        require(due + row["begin_ns"] >= previous, "reordered attempts")
        previous = due + row["committed_ns"]
        released[name] = due + row["returned_ns"]
        require(released[name] <= sample["return_ns"], "slot leak")
    for (name, generation, elapsed), expected_path in zip(
        sample["recovered"], retired, strict=True
    ):
        require(elapsed > 0 and (name, generation) == expected_path, "wrong recovery")
    require(sample["peer_digest"] == digest(received), "different peer bytes")


def verify_losses(crashes):
    data, want = case("network_paths")
    plan = data["send"]
    points = plan["lost_after_consumption"]
    require([entry["point"] for entry in crashes] == list(points), "interruption matrix")
    for entry in crashes:
        require(
            entry["peer_bytes"] == points[entry["point"]]
            and entry["ticket_bytes"] == plan["request_bytes"],
            "wrong loss point",
        )
        require(
            entry["after"] == plan["on_restart"]["available_path"]
            and entry["state"] == "reconcile",
            "wrong recovery",
        )
        require(
            all(entry[k] == v for k, v in plan["durable_consumption"].items()), "another issuance"
        )
        for k in (
            "consumptions",
            "reissues",
            "held_while_unknown",
            "unique_filled_units",
            "remaining_units",
        ):
            require(entry[k] == want["send"][k], "lost recovery evidence")
    require(len({c["identity"] for c in crashes}) == 1, "changed fingerprint")


def read(folder: Path):
    meta = json.loads((folder / "manifest.json").read_bytes())
    require(digest(PROTOCOL.read_bytes()) == meta["protocol"], "different protocol")
    cases = tuple(schedule())
    require(meta["schedule"] == digest(wire(list(map(asdict, cases)))), "different case order")
    verify_losses(meta["crashes"])
    files = {}
    for spec in cases:
        key = f"{spec.repeat}-{spec.fault}-{spec.levels}.json.gz"
        files.setdefault(key, []).append(spec)
    require(files.keys() == meta["files"].keys(), "missing trial groups")
    for name, group in files.items():
        raw = (folder / name).read_bytes()
        require(digest(raw) == meta["files"][name], "archive changed")
        for sample, spec in zip(json.loads(gzip.decompress(raw)), group, strict=True):
            verify(sample, spec)
            yield spec, sample
