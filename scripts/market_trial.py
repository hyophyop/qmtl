"""Run the declared processing matrix, without opening any network connections."""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import process_time_ns
from unittest.mock import patch

from qmtl_runtime import market_store
from qmtl_runtime.artifact import artifact
from qmtl_runtime.market_history import Decision
from qmtl_runtime.market_plan import Binance
from qmtl_runtime.market_receiver import Group, Lane, Scope
from qmtl_runtime.market_store import DDL, Job, Phase, change, check_job, replay, writer
from qmtl_runtime.market_stream import Route

from .latency_io import digest, kernel_path, wire
from .market_capture import host, save, version
from .market_pairs import load, sample
from .market_recording import micros, recording
from .market_schedule import POLICY, PREFIX, REVISION, Arm, build, matrix, rotation


class Meter:
    """Instrument only after the real consumer commit; keep all rows and file writes."""

    def __init__(self, events, files, commands):
        self.index = {e.identity: i for i, e in enumerate(events)}
        self.commands = commands
        self.files = files
        self.rows = {key: [] for key in files}
        self.original = market_store.record

    def record(self, db, job, name, cut, events):
        after = self.original(db, job, name, cut, events)
        if events and isinstance(events[0], Decision):
            committed = micros()
            key = job.run, name
            for pick, decision in zip(cut.history.pending, events, strict=True):
                index = self.index[(name, decision.update)]
                payload = (
                    wire([job.run, name, decision.update, decision.outcome, decision.order]) + b"\n"
                )
                if self.files[key].write(payload) != len(payload):
                    raise ValueError("partial decision record")
                recorded = micros()
                self.rows[key].append(
                    [
                        index,
                        pick.path.connection,
                        pick.path.generation,
                        pick.received_us,
                        pick.checked_us,
                        decision.applied_us,
                        decision.completed_us,
                        committed,
                        recorded,
                        decision.order,
                        decision.outcome,
                        len(payload),
                    ]
                )
                if job.run == "A":
                    self.commands.send(index)
        return after


def readers(db, events, arm, spec, path, folder, scope):
    writer = scope.enter_context(closing(market_store.Writer(path)))
    names = sorted(set(e.quote.name for e in events))
    plan = Binance.book_ticker(names, connections=arm.paths, shards=arm.shards).latest(
        spec["ttl_us"], spec["minimum_bps"]
    )
    groups = {}
    lanes = {}
    files = {}
    for reader in range(arm.readers):
        run = "AB"[reader]
        job = Job(run, run, "trial", plan)
        change(db, job, check_job(db, job, initial=True), Phase.STARTED)
        selected = {}
        for name in names:
            current = Lane(job, name, replay(db, job, name), writer.transaction, micros)
            selected[name] = current
            lanes[run, name] = current
            files[run, name] = scope.enter_context(
                (folder / f"{run}-{name}").open("xb", buffering=0)
            )
        for key in Scope.for_job(job, 1 if arm.shared else reader + 1):
            if key not in groups:
                group = Group(key, db, micros)
                for i in range(1, arm.paths + 1):
                    group.opened(Route(i, 1))
                groups[key] = group
            groups[key].join(run, selected)
    return groups, lanes, files


async def feed(groups, events, schedule, base):
    frames = []
    handoff = {}
    receipts = [{} for _ in range(PREFIX)] if schedule.replacement else []
    for step in schedule.steps:
        remaining = base + step.due - micros()
        if remaining > 0:
            await asyncio.sleep(remaining / 1e6)
        path = Route(step.slot, step.generation)
        if step.action == "lost":
            if schedule.replacement:
                start = micros()
                slot, scores = rotation([(p[1], p[2]) for p in receipts])
                if slot != step.slot or scores != schedule.replacement["observed_us"]:
                    raise ValueError("winner differs at handover")
                handoff["score_start"] = start
                handoff["retired"] = micros()
            for group in groups.values():
                group.lost(path, "injected")
            continue
        if step.action == "open":
            if schedule.replacement:
                earliest = handoff["retired"] + schedule.replacement["open_us"]
                while (remaining := earliest - micros()) > 0:
                    await asyncio.sleep(remaining / 1e6)
                handoff["opened"] = micros()
            for group in groups.values():
                group.opened(path)
            continue
        event = events[step.index]
        raw = event.copies[step.path].raw
        for group in groups.values():
            if event.quote.name not in group.scope.names:
                continue
            received = micros()
            group.frame(path, raw, received_us=received)
            frames.append([step.index, step.path, step.due, received, micros(), len(raw)])
            if step.index < len(receipts):
                receipts[step.index][step.path] = event.copies[step.path].received
            if len(frames) % 32 == 0:
                await asyncio.sleep(0)
    return frames, handoff


async def trial(load_name, arm, events, opening, spec):
    schedule = build(arm, load_name, events, opening)
    with TemporaryDirectory() as scratch, ExitStack() as scope:
        root = Path(scratch)
        path = root / "state.sqlite"
        db = scope.enter_context(writer(path))
        db.execute("pragma journal_mode=wal")
        db.executescript(DDL)
        groups, lanes, files = readers(db, events, arm, spec, path, root, scope)
        with recording(root, len(schedule.due)) as commands:
            meter = Meter(events, files, commands)
            with patch.object(market_store, "record", meter.record):
                cpu = process_time_ns()
                base = micros()
                frames, handoff = await feed(groups, events, schedule, base)
                through = micros()
                await asyncio.gather(*(lane.flush() for lane in lanes.values()))
                drained = micros()
                recording_result = commands.finish()
                finished = micros()
                elapsed_cpu = process_time_ns() - cpu
        stats = {}
        for (run, name), lane in lanes.items():
            latest = replay(db, lane.job, name)
            if lane.error or latest != lane.cut or latest.history.pending:
                raise ValueError("incomplete or inconsistent recording")
            rows = meter.rows[run, name]
            if (
                latest.history.count != len(rows)
                or sum(r[-1] for r in rows) != files[run, name].tell()
            ):
                raise ValueError("missing local evidence")
            stats[run + "-" + name] = dict(
                rows=rows,
                peak=lane.peak,
                skipped=lane.skipped,
                entries=latest.entries,
                seal=latest.digest,
                backlog=len(lane.queue) + lane.flushing,
            )
        payload_bytes = db.execute("select sum(length(body)) from market_log").fetchone()[0]
        return dict(
            arm=dataclasses.asdict(arm),
            load=load_name,
            base=base,
            through=through,
            drained=drained,
            finished=finished,
            cpu_ns=elapsed_cpu,
            ledger_bytes=payload_bytes,
            copies=frames,
            handoff=handoff,
            groups=[g.status() for g in groups.values()],
            lanes=stats,
            recording=recording_result,
            unavailable=schedule.unavailable,
            replacement=schedule.replacement,
        )


def pilot():
    for n in [1, 8]:
        for traffic in ("burst", "normal"):
            yield 0, traffic, Arm(str(n), n)


async def acquire(source, mode):
    data, protocol, events, _, _ = load(source)
    cells = sample(events, protocol)
    hot = sample(events, protocol, hotspot=POLICY["hotspot"])
    spec = protocol["replay"]
    observed = dict(
        source=digest(source.read_bytes()),
        policy=digest(REVISION.read_bytes()),
        started=datetime.now(timezone.utc).isoformat(),
        version=version(),
        artifact=artifact(kernel_path()),
        host=host(),
        mode=mode,
        samples=[],
    )
    order = matrix(spec) if mode == "matrix" else pilot()
    for repeat, load_name, arm in order:
        tape = hot if load_name == "hotspot" else cells
        row = await trial(load_name, arm, tape, data["handshakes_us"], spec)
        observed["samples"].append(dict(repeat=repeat, **row))
        print(
            datetime.now(timezone.utc).isoformat(),
            repeat,
            load_name,
            arm.name,
            "cpu_ms",
            round(row["cpu_ns"] / 1e6, 2),
            "drain_us",
            row["drained"] - row["through"],
            flush=True,
        )
    observed["finished"] = datetime.now(timezone.utc).isoformat()
    return observed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--mode", choices=["matrix", "pilot"], default="matrix")
    args = parser.parse_args()
    if args.dest.exists():
        parser.error("Output already exists")
    print(save(args.dest, asyncio.run(acquire(args.source, args.mode))))


if __name__ == "__main__":
    main()
