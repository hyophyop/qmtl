"""Fixed paired E3/E4 experiment. The peer lives on the other end of a local socket pair."""

from __future__ import annotations

import json
import resource
import sys
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path
from time import perf_counter_ns as stamp
from time import process_time_ns, sleep, thread_time_ns

from qmtl_runtime.dispatch import Journal, command_record
from qmtl_runtime.dispatch_gate import Intent, Lane, Prepared
from qmtl_runtime.dispatch_mock import Recorder, Transmission, ticket
from qmtl_runtime.dispatch_pool import End, Link, Pool, Selection
from qmtl_runtime.dispatch_warm import Read, Warmup, Window, health
from qmtl_runtime.path_policy import Capacity

from .dispatch_cases import cancel, config, fact, grant, quote, request, reserve, send
from .latency_io import digest, wire
from .market_report import require

OUTPUT = Path(__file__).resolve().parents[1] / "verification" / "m12-send"
PROTOCOL = OUTPUT / "protocol.json"
P = json.loads(PROTOCOL.read_text())
LIMITS = P["limits"]
TTL = LIMITS["activation_deadline_us"]


@dataclass(frozen=True, slots=True)
class Case:
    repeat: int
    fault: str
    levels: int
    split: bool
    warm: str
    selection: str

    @property
    def market(self):
        return "Y" if self.fault == "switch" else "X"


def schedule():
    arms = list(product(P["split"], P["warm"], P["selection"]))
    for repeat in range(P["repeats"]):
        for i, fault in enumerate(P["cases"]):
            for j, n in enumerate(P["levels"]):
                start = (7 * repeat + 3 * i + j) % len(arms)
                group = arms[start:] + arms[:start]
                if (repeat + i + j) % 2:
                    group.reverse()
                for arm in group:
                    yield Case(repeat, fault, n, *arm)


def layout(case):
    lanes = (Lane.NEW, Lane.NEW, Lane.CANCEL, Lane.CANCEL) if case.split else (Lane.SHARED,) * 4
    links = tuple(Link(str(i), lane, 1) for i, lane in enumerate(lanes))
    return Pool.open(1, links, Selection(case.selection), LIMITS["fresh_us"])


def wave(case):
    for phase in ("open", "cancel", "replace"):
        for i in range(case.levels):
            order = ("R" if phase == "replace" else "O") + str(i)
            yield phase, str(i), request(order, 1, price=10 + i, market=case.market)


def seed(owner, case):
    for market in ("X",) if case.market == "X" else ("X", "Y"):
        owner.apply(f"quote{market}", quote(0, market=market, expires=TTL))
    for phase, i, r in wave(case):
        if phase == "replace" or (phase == "open" and i != "0"):
            continue
        kind = "exposure" if phase == "open" else "cancel"
        row = owner.apply(f"grant{kind}{i}", grant(r, 0, kind, expires=TTL, bound=(TTL, 0)))
        require(row.frame["result"] == "stored", "invalid permission")


def proposal(owner, phase, i, r, version, now):
    if phase == "cancel":
        event = cancel(r, now, version, k=f"C{i}", deadline=TTL)
    else:
        row = owner.apply(f"reserve{r['id']}", reserve(r, now, version, deadline=TTL))
        require(row.frame["result"] == "stored", "failed reservation")
        version += 1
        event = send(r, now, version, deadline=TTL)
    intent = Intent.request(
        f"{phase}{i}", command=event["command"], version=version, cut=event["cut"]
    )
    return intent, version + 1


def pause(until_ns):
    remaining = until_ns - stamp()
    if remaining > 0:
        sleep(remaining / 1_000_000_000)


@dataclass(frozen=True, slots=True)
class Body:
    slot: Prepared
    row: dict
    due: int
    stalled: bool


def failed_read(client: Recorder, link: Link, now: int) -> Read:
    """Interrupt the selected peer only when a probe is actually issued."""
    client.pairs[link.name].peer.close()
    return health(client, link, now)


class Peer:
    """Drive independent bodies without parking a ready command behind another link."""

    def __init__(self, client, case, base):
        self.client = client
        self.case = case
        self.base = base
        self.pending: list[Body] = []
        self.warm = []
        self.recovered = []
        self.warmed = set()
        self.switched_ns = 0
        self.previously_written = set()

    def reopen(self, name, generation):
        start = stamp()
        self.client.reconnect(name, generation + 1)
        self.recovered.append((name, generation, stamp() - start))

    def window(self):
        signal = self.client.clock_us() + LIMITS["window_us"]
        mode = self.case.warm
        if mode != "off":
            n = int(mode[-1])
            selection = Selection(mode[:-1])
            probe = failed_read if self.case.fault == "failed_read" else health
            before = stamp()
            cpu = thread_time_ns()
            allowance = Window(
                n, Capacity("health", 10, 0, 2), signal, LIMITS["warm_cpu_ns"], LIMITS["lead_us"]
            )
            reads = Warmup(allowance).run(self.client, selection, lambda: False, probe=probe)
            for read in reads:
                if read.ok:
                    self.warmed.add(self.client.pairs[read.connection])
                else:
                    self.reopen(read.connection, read.generation)
            self.warm.append(
                dict(
                    signal=signal,
                    cpu_ns=thread_time_ns() - cpu,
                    wall_ns=stamp() - before,
                    reads=[asdict(read) for read in reads],
                )
            )
        return self.base + signal * 1000

    def prepare(self):
        first = self.window()
        if self.case.fault == "switch":
            pause(first)
            switch = stamp()
            self.client.reconnect("0", 2)
            self.switched_ns = stamp() - switch
            return self.window()
        return first + (12_000_000 if self.case.fault == "idle" else 0)

    def advance(self, due):
        while self.pending and min(item.due for item in self.pending) <= due:
            self.drain(wait=True)
        pause(due)

    def drain(self, *, wait=False):
        if wait:
            require(bool(self.pending), "no eligible connection and no recoverable slot")
            pause(min(item.due for item in self.pending))
        later = []
        for item in self.pending:
            if item.due > stamp():
                later.append(item)
                continue
            slot = item.slot
            path = slot.attempt
            if item.stalled:
                require(self.client.finish(slot, End.TIMEOUT), "missed timeout")
                self.reopen(path.connection, path.generation)
                require(not self.client.finish(slot, End.COMPLETE), "double return")
                item.row["end"] = "timeout"
            else:
                pair = self.client.pairs[path.connection]
                pair.peer.sendall(b"OK")
                require(pair.sender.recv(2) == b"OK", "bad body")
                require(self.client.finish(slot, End.COMPLETE), "lost response")
                item.row["end"] = "complete"
            item.row["returned_ns"] = stamp() - item.row["due_ns"]
        self.pending = later

    def offer(self, owner, intent, phase, i, due_ns, begin_ns, after_reserve):
        select_ns = 0
        probes = 0
        while True:
            self.drain()
            before = stamp()
            choice = self.client.prepare(intent, TTL)
            select_ns += stamp() - before
            probes += 1
            if choice is not None:
                break
            require(stamp() - after_reserve < LIMITS["max_wait_us"] * 1000, "slot starvation")
            self.drain(wait=True)
        slot = choice.slot
        path = slot.attempt
        pair = self.client.pairs[path.connection]
        first_cancel = phase == "cancel" and i == "0"
        if first_cancel and self.case.fault == "interrupt":
            pair.peer.close()
        selected = stamp()
        result = self.client.send(owner, slot)
        require(isinstance(result, Transmission), "proposal blocked")
        received = pair.peer.recv(128) if result.complete else b""
        arrived = stamp() if received else None
        row = dict(
            id=intent.command,
            hash=result.issued.fingerprint,
            phase=phase,
            due_ns=due_ns,
            begin_ns=begin_ns - due_ns,
            reserved_ns=after_reserve - due_ns,
            selected_ns=selected - due_ns,
            selector_ns=select_ns,
            probes=probes,
            committed_ns=result.committed_ns - due_ns,
            first_ns=result.first_ns - due_ns if result.first_ns else None,
            last_ns=result.last_ns - due_ns if result.last_ns else None,
            peer_ns=arrived - due_ns if arrived else None,
            written=result.written,
            link=path.connection,
            generation=path.generation,
            baseline=choice.baseline,
            candidate=choice.candidate,
            warmed=pair in self.warmed,
            reused=pair in self.previously_written,
            held=result.issued.account_reserved,
            outstanding=self.client.pool.outstanding,
        )
        if not received:
            require(
                result.error == "write_failed" and not result.written, "unexpected interruption"
            )
            row["end"] = "error"
            self.reopen(path.connection, path.generation)
            row["returned_ns"] = stamp() - due_ns
        else:
            self.previously_written.add(pair)
            pair.peer.sendall(b"H")
            require(pair.sender.recv(1) == b"H", "bad response header")
            stalled = first_cancel and self.case.fault == "stall"
            delayed = self.case.fault == "delayed" and path.connection in ("0", "2")
            wait_ns = 20_000_000 if stalled or delayed else 0
            self.pending.append(Body(slot, row, stamp() + wait_ns, stalled))
            self.drain()
        return row, received


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime + usage.ru_stime) * 1e9)


def trial(folder: Path, kernel: Path, case: Case):
    children = child_cpu()
    total = process_time_ns()
    start = stamp()
    path = folder / "local.db"
    rows = []
    payloads = []
    with Journal(path, kernel, config(2 * case.levels), create=True) as owner:
        seed(owner, case)
        base = stamp()

        def clock():
            return (stamp() - base) // 1000

        with Recorder(layout(case), clock) as client:
            peer = Peer(client, case, base)
            signal = peer.prepare()
            refresh = signal + case.levels * 10_000_000
            version = 0
            for phase, i, r in wave(case):
                due = signal if phase == "open" else refresh
                peer.advance(due)
                begin = stamp()
                intent, version = proposal(owner, phase, i, r, version, clock())
                row, payload = peer.offer(owner, intent, phase, i, due, begin, stamp())
                rows.append(row)
                payloads.append(payload)
            while peer.pending:
                peer.drain(wait=True)
            require(
                not client.pool.outstanding and len(client.pairs) == 4, "slot or connection leak"
            )
            returned = stamp()
            original = owner.read()
            records = [command_record(f) for f in original.frames if f["result"] == "consumed"]
            require(
                len(records) == 3 * case.levels
                and original.frames[-1]["reserved"] == case.levels * 2,
                "lost hold",
            )
            for row, payload, record in zip(rows, payloads, records, strict=True):
                del row["due_ns"]
                require(
                    record["digest"] == row["hash"] and record["command"]["id"] == row["id"],
                    "wrong logical order",
                )
                require(payload == ticket(record)[: row["written"]], "different manifest")
                if row["end"] == "error":
                    continue
                k = row["id"]
                reply = (
                    fact(clock(), "cancel_final", id=k, cumulative=0)
                    if row["phase"] == "cancel"
                    else fact(clock(), "accepted", order=k, post_only=True)
                )
                notice = owner.apply(f"reply{k}", reply)
                require(not notice.frame.get("reason"), "wrong notice")
            final = owner.read()
            require(original.issued == final.issued, "lost original record")
            held = final.frames[-1]["reserved"]
            require(held == case.levels + int(case.fault == "interrupt"), "wrong reconciliation")
            reconciled = stamp()
            logical_bytes = sum(map(len, map(wire, records)))
            storage = sum(entry.stat().st_size for entry in folder.glob("local.db*"))
            recorded = sum(
                len(wire(e)) + len(wire(f)) for e, f in zip(final.events, final.frames, strict=True)
            )
    end = stamp()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return dict(
        case=asdict(case),
        rows=rows,
        signal_ns=signal - start,
        refresh_ns=refresh - start,
        return_ns=returned - start,
        reconcile_ns=reconciled - returned,
        close_ns=end - reconciled,
        wall_ns=end - start,
        cpu_ns=process_time_ns() - total,
        kernel_cpu_ns=child_cpu() - children,
        peak_bytes=peak if sys.platform == "darwin" else peak * 1024,
        warm=peer.warm,
        switched_ns=peer.switched_ns,
        recovered=peer.recovered,
        held=held,
        logical_bytes=logical_bytes,
        recorded_bytes=recorded,
        storage=storage,
        manifest=digest(wire(records)),
        peer_digest=digest(b"".join(payloads)),
    )
