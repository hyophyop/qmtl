"""Bounded recording connections. One stream at a time per physical link.

The immutable session has no writer or account. Finish by lease identity, so
a late callback from a drained connection cannot free its successor.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum
from types import MappingProxyType

from .dispatch_gate import Action, Intent, Lane, Prepared, check
from .dispatch_path import Attempt
from .transport import identifier, natural


class Selection(str, Enum):
    OFF = "off"
    OBSERVE = "observe"
    APPLY = "apply"


class End(str, Enum):
    UNUSED = "unused"
    COMPLETE = "complete"
    TIMEOUT = "timeout"
    ERROR = "error"
    INTERRUPTED = "interrupted"


@dataclass(frozen=True, slots=True)
class Sample:
    at_us: int
    elapsed_us: int
    last_pick: int

    def __post_init__(self):
        natural(self.at_us)
        natural(self.elapsed_us)
        natural(self.last_pick)


@dataclass(frozen=True, slots=True)
class Link:
    name: str
    lane: Lane
    generation: int
    online: bool = True
    busy: Prepared | None = None
    sample: Sample | None = None

    def __post_init__(self):
        identifier(self.name)
        check(isinstance(self.lane, Lane) and natural(self.generation) > 0)
        check(type(self.online) is bool)
        check(self.sample is None or isinstance(self.sample, Sample))
        if self.busy is not None:
            check(self.online and isinstance(self.busy, Prepared))
            path = self.busy.attempt
            check(
                (path.connection, path.pool, path.generation)
                == (self.name, self.lane.value, self.generation)
            )

    def finish(self, end: End, sample: Sample | None) -> Link:
        if end is End.UNUSED:
            return replace(self, busy=None)
        return Link(
            self.name, self.lane, self.generation, online=end is End.COMPLETE, sample=sample
        )


def prefer(first: Link, other: Link, now_us: int, max_age_us: int, turn: int) -> Link:
    """Compare two known recent completions. Periodically force rotation."""
    left, right = first.sample, other.sample
    if left is None or right is None:
        return first
    if any(not 0 <= now_us - s.at_us <= max_age_us for s in (left, right)):
        return first
    if turn - left.last_pick >= 4:
        return first
    return other if right.elapsed_us < left.elapsed_us else first


@dataclass(frozen=True, slots=True)
class Assignment:
    slot: Prepared
    baseline: str
    candidate: str | None


@dataclass(frozen=True, slots=True)
class _Plan:
    id: int
    selection: Selection
    max_age_us: int
    index: Mapping[str, int]
    exposure: int
    urgent: int


def _following(available: int, cursor: int) -> int:
    """Next free bit in circular order. The caller has ruled out an empty mask."""
    suffix = available & (-1 << cursor)
    start = suffix or available
    return (start & -start).bit_length() - 1


@dataclass(frozen=True, slots=True)
class Pool:
    """Compile memberships once. Only the changed bit and link advance per event."""

    _plan: _Plan
    links: tuple[Link, ...]
    _ready: int
    turn: int = 0
    cursor: int = 0
    cancel_cursor: int = 0

    @classmethod
    def open(
        cls,
        plan: int,
        links: tuple[Link, ...],
        selection: Selection = Selection.OFF,
        max_age_us: int = 1_000_000,
    ) -> Pool:
        check(natural(plan) > 0 and isinstance(selection, Selection) and natural(max_age_us) > 0)
        check(isinstance(links, tuple) and 2 <= len(links) <= 8)
        index = {}
        exposure = urgent = ready = 0
        for i, link in enumerate(links):
            check(isinstance(link, Link) and link.name not in index)
            check(link.busy is None and link.sample is None)
            index[link.name] = i
            if link.lane.allows(Action.NEW):
                exposure |= 1 << i
            if link.lane.allows(Action.CANCEL):
                urgent |= 1 << i
            if link.online:
                ready |= 1 << i
        check({link.lane for link in links} in ({Lane.SHARED}, {Lane.NEW, Lane.CANCEL}))
        layout = _Plan(plan, selection, max_age_us, MappingProxyType(index), exposure, urgent)
        return cls(layout, links, ready)

    @property
    def outstanding(self) -> int:
        return sum(link.busy is not None for link in self.links)

    def _change(self, link: Link, **values) -> Pool:
        index = self._plan.index[link.name]
        updated = self.links[:index] + (link,) + self.links[index + 1 :]
        bit = 1 << index
        ready = self._ready | bit if link.online and link.busy is None else self._ready & ~bit
        return replace(self, links=updated, _ready=ready, **values)

    def prepare(
        self, intent: Intent, now_us: int, expires_us: int
    ) -> tuple[Pool, Assignment | None]:
        """Keep the last free shared link for risk reduction. No waiting or retries."""
        check(isinstance(intent, Intent))
        if natural(now_us) >= natural(expires_us) or now_us > intent.deadline:
            return self, None
        plan = self._plan
        urgent = intent.action is Action.CANCEL
        available = self._ready & (plan.urgent if urgent else plan.exposure)
        if not available:
            return self, None
        if not urgent and plan.exposure == plan.urgent and available.bit_count() == 1:
            return self, None
        index = _following(available, self.cancel_cursor if urgent else self.cursor)
        first = chosen = self.links[index]
        candidate = None
        if plan.selection is not Selection.OFF and (rest := available ^ (1 << index)):
            other = self.links[_following(rest, index + 1)]
            candidate = prefer(first, other, now_us, plan.max_age_us, self.turn)
            if plan.selection is Selection.APPLY:
                chosen = candidate
        stream = self.turn + 1
        path = Attempt(
            intent.command, plan.id, chosen.lane.value, chosen.name, chosen.generation, stream, 1
        )
        slot = Prepared(intent, path, expires_us)
        following = plan.index[chosen.name] + 1
        pool = self._change(
            replace(chosen, busy=slot),
            turn=stream,
            cursor=self.cursor if urgent else following,
            cancel_cursor=following if urgent else self.cancel_cursor,
        )
        return pool, Assignment(slot, first.name, None if candidate is None else candidate.name)

    def current(self, slot: Prepared) -> Prepared | None:
        index = self._plan.index.get(slot.attempt.connection)
        return None if index is None else self.links[index].busy

    def finish(
        self, slot: Prepared, end: End, now_us: int, *, started_us: int | None = None
    ) -> Pool:
        check(isinstance(slot, Prepared) and isinstance(end, End))
        natural(now_us)
        if self.current(slot) is not slot:
            return self
        link = self.links[self._plan.index[slot.attempt.connection]]
        sample = None
        if end is End.COMPLETE and self._plan.selection is not Selection.OFF:
            check(natural(started_us) <= now_us)
            sample = Sample(now_us, now_us - started_us, slot.attempt.stream)
        return self._change(link.finish(end, sample))

    def disconnect(self, name: str) -> Pool:
        index = self._plan.index.get(identifier(name))
        check(index is not None)
        link = self.links[index]
        return self._change(Link(name, link.lane, link.generation, online=False))

    def reconnect(self, name: str, generation: int) -> Pool:
        """The adapter has already retired the old socket, including its pending stream."""
        index = self._plan.index.get(identifier(name))
        check(index is not None)
        prior = self.links[index]
        check(natural(generation) > prior.generation)
        return self._change(Link(name, prior.lane, generation))
