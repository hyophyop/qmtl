"""Lifetimes of the public sockets. The DAG service owns one private event loop."""

from __future__ import annotations

import asyncio
import random
import sqlite3
import threading
from dataclasses import dataclass

from . import market_socket
from .market_history import Clock
from .market_plan import MAX_CONNECTIONS
from .market_receiver import Group, Lane, Scope
from .market_store import Checkpoint, Job, Writer, writer
from .market_stream import Reason, Route
from .path_policy import Capacity
from .transport import Failure


@dataclass(frozen=True, slots=True)
class View:
    groups: list[dict]
    symbols: dict[str, dict]
    cuts: dict[str, Checkpoint]


def _unconfirmed(lanes: dict[str, Lane]) -> Failure | None:
    for name, lane in lanes.items():
        if lane.error:
            return Failure(
                "recovery_required", stage="market", context={"symbol": name, **lane.error.context}
            )
    return None


def _reserve(path: str, now: Clock, connection: int) -> Route | market_socket.Cooldown:
    with writer(path) as db:
        return market_socket.allocate(db, now(), connection)


def required(existing: dict[Scope, Group], requested: tuple[Scope, ...]) -> int:
    return sum(s.replicas for s in set(existing).union(requested))


class Network:
    def __init__(self, path: str, now: Clock, open_stream=market_socket.stream):
        self.path = path
        self.writer: Writer | None = None
        self.now = now
        self.open_stream = open_stream
        self.groups: dict[Scope, Group] = {}
        self.links: dict[Scope, list[asyncio.Task]] = {}
        self.runs: dict[str, tuple[Scope, ...]] = {}
        self.closing: set[asyncio.Task] = set()
        self.reader: sqlite3.Connection | None = None

    async def _link(self, group: Group, connection: int):
        failures = 0
        while True:
            opened = False
            try:
                path = await asyncio.to_thread(_reserve, self.path, self.now, connection)
                if isinstance(path, market_socket.Cooldown):
                    group.shortfall[connection] = "rate_limited"
                    await asyncio.sleep(path.delay_us / 1_000_000)
                    continue
                group.shortfall[connection] = "connecting"
                async with self.open_stream(group.scope.names) as frames:
                    group.opened(path)
                    opened = True
                    reason = "disconnected"
                    try:
                        async for raw in frames:
                            group.frame(path, raw, received_us=self.now())
                            failures = 0
                            if group.ordinal % 32 == 0:
                                await asyncio.sleep(0)
                    except Failure as exc:
                        reason = exc.code
                    finally:
                        # The close handshake can block. Fence this generation
                        # at the moment reading ends, before awaiting cleanup.
                        group.lost(path, reason)
            except Failure as exc:
                reason = exc.code
            except TimeoutError:
                reason = "timeout"
            except sqlite3.Error:
                reason = "attempt_log_unavailable"
            except (OSError, EOFError):
                reason = "disconnected" if opened else "connection_failed"
            group.shortfall[connection] = reason
            backoff = min(30, 2 ** min(failures, 5))
            failures += 1
            await asyncio.sleep(backoff * random.uniform(0.8, 1.2))

    async def check(self, job: Job, version: int) -> tuple[Scope, ...]:
        scopes = Scope.for_job(job, version)
        closing = sum(not t.done() for t in self.closing)
        slots = Capacity("slots", MAX_CONNECTIONS, closing, reserved=0)
        cost = required(self.groups, scopes)
        if not slots.fits(cost):
            raise Failure(
                "capacity_exceeded",
                stage="market",
                context={"required": cost + closing, "limit": slots.limit},
            )
        return scopes

    async def start(self, job: Job, version: int, cuts: dict[str, Checkpoint]):
        # An earlier advisory check cannot reserve capacity across recovery work.
        scopes = await self.check(job, version)
        if self.reader is None:
            self.writer = Writer(self.path)
            self.reader = sqlite3.connect(self.path, timeout=2)
            self.reader.execute("pragma query_only=on")
        lanes = {
            name: Lane(job, name, cut, self.writer.transaction, self.now)
            for name, cut in cuts.items()
        }
        for scope in scopes:
            if scope not in self.groups:
                group = Group(scope, self.reader, self.now)
                self.groups[scope] = group
                self.links[scope] = [
                    asyncio.create_task(self._link(group, index))
                    for index in range(1, scope.replicas + 1)
                ]
            self.groups[scope].join(job.run, lanes)
        self.runs[job.run] = scopes

    async def inspect(self, run: str, *, resuming: bool = False) -> View:
        for scope in self.runs[run]:
            for task in self.links[scope]:
                if task.done() and not task.cancelled():
                    raise Failure("recovery_required", stage="market") from task.exception()
        groups = [self.groups[s] for s in self.runs[run]]
        lanes = groups[0].readers[run]
        if resuming and (fault := _unconfirmed(lanes)):
            raise fault
        at = self.now()
        return View(
            [group.status() for group in groups],
            {
                name: group.readers[run][name].status(at, bool(group.active))
                for group in groups
                for name in group.scope.names
            },
            {name: lane.cut for name, lane in lanes.items()},
        )

    async def remove(self, run: str, reason: Reason | None) -> Failure | None:
        waiting = []
        lanes = None
        for scope in self.runs.pop(run):
            group = self.groups[scope]
            lanes = group.readers.pop(run)
            if not group.readers:
                del self.groups[scope]
                for task in self.links.pop(scope):
                    self.closing.add(task)
                    task.add_done_callback(self.closing.discard)
                    task.cancel()
                    waiting.append(task)
        if lanes:
            if reason:
                for lane in lanes.values():
                    lane.interrupt(reason)
            await asyncio.gather(*(lane.flush() for lane in lanes.values()))
        if waiting:
            await asyncio.gather(*waiting, return_exceptions=True)
        return _unconfirmed(lanes) if lanes else None

    async def shutdown(self):
        for run in list(self.runs):
            await self.remove(run, Reason.RESTART)
        if self.writer:
            self.writer.close()
            self.writer = None
        if self.reader:
            self.reader.close()
            self.reader = None


class Host:
    """Bridge the synchronous command service only. Frames never cross this bridge."""

    def __init__(self, network: Network):
        self.network = network
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._serve, name="qmtl-public-receiver")
        self.thread.start()

    def _serve(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_forever()
        finally:
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            self.loop.run_until_complete(self.loop.shutdown_default_executor())
            self.loop.close()

    def call(self, message):
        return asyncio.run_coroutine_threadsafe(message, self.loop).result()

    def close(self):
        try:
            self.call(self.network.shutdown())
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join()
