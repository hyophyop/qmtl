"""Optional, one-use pre-signal health reads on the isolated recording peer."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from time import thread_time_ns

from .dispatch_gate import Lane, check
from .dispatch_mock import Recorder
from .dispatch_pool import Link, Pool, Selection
from .path_policy import Capacity
from .transport import natural

HEALTH = b"READ HEALTH\n"
OK = b"OK\n"


@dataclass(frozen=True, slots=True)
class Window:
    """Preallocated *local* read allowance. No shared external account or replenishment."""

    per_lane: int
    reads: Capacity
    signal_us: int
    cpu_ns: int
    lead_us: int

    def __post_init__(self):
        check(natural(self.per_lane) in (1, 2, 4))
        check(isinstance(self.reads, Capacity) and self.reads.scope == "health")
        check(natural(self.cpu_ns) > 0 and natural(self.lead_us) > 0)
        check(natural(self.signal_us) >= self.lead_us)


def candidates(pool: Pool, allowance: Window) -> tuple[Link, ...]:
    """Never warm the only remaining route. Shared and split spend the same budget."""
    if pool.outstanding or not allowance.reads.fits(allowance.per_lane * 2):
        return ()
    free = tuple(link for link in pool.links if link.online)
    if free and free[0].lane is Lane.SHARED:
        if len(free) < 2:
            return ()
        return tuple(free[i % len(free)] for i in range(2 * allowance.per_lane))
    entry = tuple(link for link in free if link.lane is Lane.NEW)
    cancel = tuple(link for link in free if link.lane is Lane.CANCEL)
    if min(len(entry), len(cancel)) < 2:
        return ()
    return tuple(
        group[i % len(group)] for i in range(allowance.per_lane) for group in (entry, cancel)
    )


@dataclass(frozen=True, slots=True)
class Read:
    connection: str
    generation: int
    started_us: int
    request_bytes: int
    response_bytes: int

    @property
    def ok(self):
        return self.request_bytes == len(HEALTH) and self.response_bytes == len(OK)


def health(client: Recorder, link: Link, now: int) -> Read:
    """Both endpoints are local. No wait, authentication, redirection or partial retry."""
    pair = client.pairs[link.name]
    sent = reply = 0
    try:
        pair.sender.setblocking(False)
        pair.peer.setblocking(False)
        sent = pair.sender.send(HEALTH)
        if sent == len(HEALTH) and pair.peer.recv(len(HEALTH)) == HEALTH:
            if pair.peer.send(OK) == len(OK) and pair.sender.recv(len(OK)) == OK:
                reply = len(OK)
    except OSError:
        pass
    finally:
        for endpoint in (pair.sender, pair.peer):
            if endpoint.fileno() >= 0:
                endpoint.settimeout(1)
    return Read(link.name, link.generation, now, sent, reply)


class Warmup:
    """Consumed on first use, including interruptions, failures and skipped probes."""

    def __init__(self, window: Window):
        check(isinstance(window, Window))
        self.window: Window | None = window

    def run(
        self,
        client: Recorder,
        mode: Selection,
        ready: Callable[[], bool],
        *,
        probe: Callable[[Recorder, Link, int], Read] = health,
    ) -> tuple[Read, ...]:
        check(isinstance(mode, Selection))
        window, self.window = self.window, None
        if window is None or mode is Selection.OFF:
            return ()
        start = thread_time_ns()
        snapshot = client.pool
        records = []
        for link in candidates(snapshot, window):
            if ready() or thread_time_ns() - start >= window.cpu_ns:
                break
            now = natural(client.clock_us())
            if now + window.lead_us >= window.signal_us or client.pool is not snapshot:
                break
            if mode is Selection.OBSERVE:
                continue
            result = probe(client, link, now)
            records.append(result)
            if not result.ok:
                client.disconnect(link.name)
                break
        return tuple(records)
