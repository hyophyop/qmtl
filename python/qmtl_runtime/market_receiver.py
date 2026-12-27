"""One serialized check order per group and independent consumer/symbol queues."""

from __future__ import annotations

import asyncio
import sqlite3
from collections import Counter, deque
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from .market_history import BATCH, Clock, Interruption
from .market_plan import positive
from .market_socket import parse_frame
from .market_store import Checkpoint, Job, commit_pending, record, selected
from .market_stream import SESSION, Hold, Pick, Quote, Reason, Route, choose
from .transport import Failure

BACKLOG = 256


@dataclass(frozen=True, slots=True)
class Scope:
    """Same public permission generation, topology and freshness. Decisions are private."""

    names: tuple[str, ...]
    replicas: int
    ttl_us: int
    version: int

    @classmethod
    def for_job(cls, job: Job, version: int) -> tuple[Scope, ...]:
        source = job.plan.source
        return tuple(
            cls(group, source.connections, job.plan.ttl_us, positive(version))
            for group in source.groups
        )


class Lane:
    """Single consumer subscription. All mutation runs on the receiving event loop."""

    def __init__(
        self,
        job: Job,
        name: str,
        cut: Checkpoint,
        open_writer: Callable[[], AbstractContextManager[sqlite3.Connection]],
        now: Clock,
        limit: int = BACKLOG,
    ):
        self.job = job
        self.name = name
        self.cut = cut
        self.open_writer = open_writer
        self.now = now
        self.limit = positive(limit)
        self.queue: deque[Pick | Interruption] = deque()
        self.task: asyncio.Task | None = None
        self.flushing = 0
        self.peak = 0
        self.skipped = cut.history.skipped
        self.error: Failure | None = None
        self.fence = cut.history.interruption
        self.frontier = cut.history.frontier
        self.recent = {p.quote.update: p.quote for p in cut.history.pending}
        if cut.history.latest:
            q = cut.history.latest.pick.quote
            self.recent[q.update] = q

    @property
    def sealed(self) -> bool:
        return self.error is not None or bool(self.fence and self.fence.hold.sealed)

    def _schedule(self):
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._drain())

    def stop_at(self, marker: Interruption):
        if self.sealed:
            return
        # A conflict always supersedes a recoverable interruption. Repeated
        # disconnects without intervening data need only one open range.
        if not marker.hold.sealed and self.fence and not self.queue and not self.flushing:
            return
        if not marker.hold.sealed and self.queue and isinstance(self.queue[-1], Interruption):
            return
        self.fence = marker
        self.queue.append(marker)
        self._schedule()

    def accept(self, db: sqlite3.Connection, pick: Pick, *, stale: bool):
        if self.sealed:
            return
        u = pick.quote.update
        if self.frontier is not None and u <= self.frontier:
            previous = self.recent.get(u)
            if previous is None:
                try:
                    previous = selected(db, self.job, self.name, u)
                except (sqlite3.Error, Failure):
                    self.error = Failure("recovery_required", stage="market", context={"from": u})
                    return
            outcome = choose(
                pick, session=SESSION, active=pick.path, position=self.frontier, previous=previous
            )
            if isinstance(outcome, Hold):
                self.stop_at(Interruption(outcome, pick.checked_us, pick))
            return
        if stale:
            return
        self.frontier = u
        if self.flushing + len(self.queue) >= self.limit:
            self.skipped += 1
            # Coalesce only the unsaved tail. A marker already in a worker
            # owns its exact range, so further losses start a new record.
            tail = self.queue[-1] if self.queue else None
            prior = self.queue.pop() if isinstance(tail, Interruption) and tail.skipped else None
            self.fence = Interruption.omission(pick, prior)
            self.queue.append(self.fence)
            self._schedule()
            return
        self.recent[u] = pick.quote
        if len(self.recent) > self.limit + BACKLOG:
            del self.recent[next(iter(self.recent))]
        self.queue.append(pick)
        self.peak = max(self.peak, len(self.queue) + self.flushing)
        self._schedule()

    def interrupt(self, reason: Reason):
        start = 0 if self.frontier is None else min(self.frontier + 1, 2**63 - 1)
        self.stop_at(Interruption(Hold(reason, start), self.now()))

    def _commit(self, cut: Checkpoint, batch: tuple) -> Checkpoint:
        saved = record(self.open_writer(), self.job, self.name, cut, batch)
        return commit_pending(self.open_writer(), self.job, self.name, saved, self.now)

    async def _drain(self):
        while self.queue and not self.error:
            batch = [self.queue.popleft()]
            if isinstance(batch[0], Pick):
                while self.queue and len(batch) < BATCH and isinstance(self.queue[0], Pick):
                    batch.append(self.queue.popleft())
            self.flushing = len(batch)
            try:
                self.cut = await asyncio.to_thread(self._commit, self.cut, tuple(batch))
            except (Failure, sqlite3.Error, OSError):
                self.error = Failure(
                    "recovery_required",
                    stage="market",
                    context={"from": self.cut.entries + 1, "through": None},
                )
                return
            finally:
                self.flushing = 0
            if (
                self.fence is not None
                and not self.fence.hold.sealed
                and self.cut.history.interruption is None
            ):
                last = self.cut.history.latest
                if last and last.pick.quote.update >= self.fence.hold.start:
                    self.fence = None

    async def flush(self):
        if self.task is not None:
            await self.task

    def status(self, at_us: int, active: bool) -> dict:
        report = self.cut.history.status(at_us=at_us, active=active)
        if self.fence:
            report.update(
                state=self.fence.hold.reason.value, hold=self.fence.hold.wire(), observable=False
            )
        if self.error:
            report.update(state=self.error.code, hold=self.error.context, observable=False)
        report.update(queued=len(self.queue) + self.flushing, peak=self.peak, skipped=self.skipped)
        return report


class Group:
    """One physical subscription. No consumer waits for another one's WAL or decision."""

    def __init__(self, scope: Scope, db: sqlite3.Connection, now: Clock):
        self.scope = scope
        self.db = db
        self.now = now
        self.readers: dict[str, dict[str, Lane]] = {}
        self.active: dict[int, Route] = {}
        self.generations: dict[int, int] = {}
        self.shortfall = {i: "connecting" for i in range(1, scope.replicas + 1)}
        self.counters = Counter()
        self.ordinal = 0
        self.validated: dict[bytes, Quote] = {}
        self.last: dict[str, Pick] = {}
        self.faults: dict[str, Interruption] = {}

    def join(self, run: str, lanes: dict[str, Lane]):
        self.readers[run] = lanes
        for name, marker in self.faults.items():
            lanes[name].stop_at(marker)

    def opened(self, path: Route):
        i = path.connection
        if i > self.scope.replicas or self.generations.get(i, 0) >= path.generation:
            raise Failure("invalid_input", stage="market")
        self.generations[i] = path.generation
        self.active[i] = path
        self.shortfall.pop(i, None)

    def lost(self, path: Route, reason: str):
        i = path.connection
        if self.active.get(i) != path:
            if i not in self.active and self.generations.get(i, 0) < path.generation:
                self.shortfall[i] = reason
            return
        del self.active[i]
        self.shortfall[i] = reason
        self.counters["disconnects"] += 1
        if not self.active:
            for lanes in self.readers.values():
                for name in self.scope.names:
                    lanes[name].interrupt(Reason.LOST)

    def frame(
        self, path: Route, raw: bytes, *, received_us: int, session: str = SESSION
    ) -> Pick | Reason | Hold | None:
        self.ordinal += 1
        self.counters["bytes"] += len(raw)
        if self.active.get(path.connection) != path:
            self.counters["retired"] += 1
            return Reason.RETIRED
        try:
            # An exact byte match is a parse hit only. Every arrival still
            # checks its route, source session, identity and order independently.
            quote = self.validated.get(raw)
            if quote is None:
                quote = parse_frame(raw, self.scope.names)
                if self.scope.replicas > 1:
                    self.validated[raw] = quote
                    if len(self.validated) > BACKLOG:
                        del self.validated[next(iter(self.validated))]
        except Failure as exc:
            if exc.code == "server_shutdown":
                raise
            self.counters["invalid"] += 1
            self.counters[exc.code] += 1
            return None
        item = Pick(quote, path, session, self.ordinal, received_us, self.now())
        name = quote.name
        if name in self.faults:
            return self.faults[name].hold
        last = self.last.get(name)
        old = last.quote if last is not None else None
        action = choose(
            item,
            active=self.active.get(path.connection),
            session=SESSION,
            position=old.update if old else None,
            previous=old if old and old.update == quote.update else None,
        )
        if isinstance(action, Hold):
            marker = Interruption(action, item.checked_us, item)
            self.faults[name] = marker
            for lanes in self.readers.values():
                lanes[name].stop_at(marker)
            return action
        if isinstance(action, Pick):
            self.last[name] = item
            self.counters["selected"] += 1
        else:
            self.counters[action.value] += 1
        if action != Reason.DUPLICATE:
            # Older IDs also go through the indexed conflict check. They never
            # enter the decision queue again, even after an owner restart.
            for lanes in self.readers.values():
                lanes[name].accept(self.db, item, stale=action == Reason.OLD)
        return action

    def status(self) -> dict:
        return dict(
            symbols=list(self.scope.names),
            active=len(self.active),
            paths=[
                dict(connection=i, generation=self.generations.get(i), reason=self.shortfall.get(i))
                for i in sorted(self.active.keys() | self.shortfall.keys())
            ],
            counters=dict(self.counters),
        )
