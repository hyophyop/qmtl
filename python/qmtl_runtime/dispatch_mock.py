"""Single-owner recording adapter. There is deliberately no network endpoint.

A local peer gets a fixed-size ticket against a known manifest of commands.
Transport completion and applying a notice to the account are independent.
"""

from __future__ import annotations

import socket
from collections.abc import Callable
from dataclasses import dataclass
from struct import Struct
from time import perf_counter_ns

from .dispatch import Journal
from .dispatch_gate import Action, Current, Intent, Prepared, Refusal, check
from .dispatch_path import Issued
from .dispatch_pool import Assignment, End, Pool
from .transport import Failure, decode, natural

TICKET = Struct("!4sB3xqQQQQ32s")
OP = {Action.NEW: 1, Action.AMEND: 2, Action.CANCEL: 3}


def ticket(record: dict) -> bytes:
    """80-byte mock frame. The digest covers the logical command, scope and epoch."""
    command = record["command"]
    return TICKET.pack(
        b"QMT1",
        OP[Action(command["action"])],
        command["price"] or 0,
        command["quantity"] or 0,
        command["version"],
        record["epoch"],
        record["order"]["reserved"],
        bytes.fromhex(record["digest"]),
    )


@dataclass(frozen=True, slots=True)
class Skipped:
    reason: str
    duplicate: bool = False


@dataclass(frozen=True, slots=True)
class Transmission:
    issued: Issued
    written: int
    committed_ns: int
    first_ns: int | None
    last_ns: int | None
    error: str | None

    @property
    def complete(self) -> bool:
        return self.written == TICKET.size


class Pair:
    """Local sockets, bound to a single incarnation even across short writes."""

    def __init__(self):
        self.pending: Prepared | None = None
        self.started_us: int | None = None
        self.sender, self.peer = socket.socketpair()
        self.sender.settimeout(1)
        self.peer.settimeout(1)

    def close(self):
        self.sender.close()
        self.peer.close()


class Recorder:
    def __init__(self, pool: Pool, clock_us: Callable[[], int]):
        check(not pool.outstanding)
        self.pool = pool
        self.clock_us = clock_us
        self.pairs: dict[str, Pair] = {}
        try:
            for link in pool.links:
                if link.online:
                    self.pairs[link.name] = Pair()
        except BaseException:
            self.close()
            raise

    def prepare(self, intent: Intent, expires_us: int) -> Assignment | None:
        self.pool, choice = self.pool.prepare(intent, self.clock_us(), expires_us)
        return choice

    def disconnect(self, name: str):
        self.pool = self.pool.disconnect(name)
        if name in self.pairs:
            self.pairs.pop(name).close()

    def reconnect(self, name: str, generation: int):
        next_pool = self.pool.reconnect(name, generation)
        self.disconnect(name)
        self.pairs[name] = Pair()
        self.pool = next_pool

    def finish(self, slot: Prepared, end: End) -> bool:
        if self.pool.current(slot) is not slot:
            return False
        channel = self.pairs[slot.attempt.connection]
        if end is End.UNUSED and channel.pending is not None:
            return False
        if end is End.COMPLETE and channel.pending is not slot:
            return False
        after = self.pool.finish(slot, end, self.clock_us(), started_us=channel.started_us)
        channel.pending = None
        channel.started_us = None
        self.pool = after
        if end not in (End.UNUSED, End.COMPLETE):
            self.pairs.pop(slot.attempt.connection).close()
        return True

    def _observe(self, slot: Prepared) -> Current:
        now = self.clock_us()
        name = slot.attempt.connection
        pair = self.pairs.get(name)
        if pair is None:
            return Current(None, now)
        if pair.sender.fileno() < 0:
            self.disconnect(name)
            return Current(None, now)
        return Current(self.pool.current(slot), now)

    def send(
        self, journal: Journal, slot: Prepared, *, chunk: int = TICKET.size
    ) -> Transmission | Skipped:
        """Write the original socket only, never follow a redirect or retry.

        The returned send result contains no reusable bytes. A successful
        write leaves its slot occupied until the first actual termination.
        """
        check(natural(chunk) > 0 and isinstance(slot, Prepared))
        channel = self.pairs.get(slot.attempt.connection)
        if channel is not None and channel.pending is slot:
            return Skipped("in_flight", True)
        try:
            result = journal.issue(slot, lambda: self._observe(slot))
            if isinstance(result, Refusal):
                self.finish(slot, End.UNUSED)
                return Skipped(result.value)
            if result.outbound is None:
                self.finish(slot, End.UNUSED)
                return Skipped(result.frame.get("reason", result.frame["result"]), result.duplicate)
            committed = perf_counter_ns()
            record = decode(result.outbound)
            issued = Issued.restore(slot.intent.key, slot.attempt, record)
            body = memoryview(ticket(record))
            written = 0
            first = last = error = None
            while written < len(body):
                current = self._observe(slot)
                if (changed := current.refusal(slot)) is not None:
                    error = changed.value
                    break
                if current.now_us > slot.intent.deadline or current.now_us < result.frame["at"]:
                    error = "deadline_exceeded"
                    break
                if written == 0:
                    channel.pending = slot
                    channel.started_us = current.now_us
                try:
                    n = channel.sender.send(body[written : written + chunk])
                except OSError:
                    n = 0
                if not n:
                    error = "write_failed"
                    break
                last = perf_counter_ns()
                if first is None:
                    first = last
                written += n
            if error:
                self.finish(slot, End.ERROR)
            return Transmission(issued, written, committed, first, last, error)
        except BaseException:
            self.finish(slot, End.INTERRUPTED)
            raise

    def close(self):
        for name in tuple(self.pairs):
            self.disconnect(name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def reconcile(journal: Journal, issued: Issued, key: str, notice: dict):
    """Reconcile only a notice belonging to a durable consumption in this account.

    A fill can arrive on a different link and carries the order ID. A
    command response must identify the actual issued action.
    """
    if not isinstance(issued, Issued) or issued not in journal.read().issued:
        raise Failure("recovery_required", stage="dispatch")
    if not isinstance(notice, dict):
        raise Failure("invalid_input", stage="dispatch")
    kind = notice.get("type")
    if kind in ("trade", "accepted", "settle"):
        matches = notice.get("order") == issued.order
        if kind == "accepted":
            matches = matches and issued.attempt.command == issued.order
    elif kind in ("ack", "deny", "cancel_final", "amend_final"):
        matches = notice.get("id") == issued.attempt.command
    else:
        raise Failure("invalid_input", stage="dispatch")
    if not matches:
        raise Failure("request_conflict", stage="dispatch")
    return journal.apply(key, notice)
