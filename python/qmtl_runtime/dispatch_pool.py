"""Bounded recording connections. One stream at a time per physical link.

The immutable session has no writer or account. Finish by lease identity, so
a late callback from a drained connection cannot free its successor.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum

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
class Pool:
    plan: int
    links: tuple[Link, ...]
    selection: Selection = Selection.OFF
    max_age_us: int = 1000000
    turn: int = 0
    cursor: int = 0
    cancel_cursor: int = 0

    def __post_init__(self):
        check(natural(self.plan) > 0 and isinstance(self.selection, Selection))
        check(isinstance(self.links, tuple) and 2 <= len(self.links) <= 8)
        check(all(isinstance(link, Link) for link in self.links))
        check(len({link.name for link in self.links}) == len(self.links))
        check({link.lane for link in self.links} in ({Lane.SHARED}, {Lane.NEW, Lane.CANCEL}))
        check(natural(self.max_age_us) > 0 and natural(self.cursor) < len(self.links))
        check(natural(self.cancel_cursor) < len(self.links))
        natural(self.turn)
        for link in self.links:
            if link.busy is not None:
                check(link.busy.attempt.plan == self.plan and link.busy.attempt.stream <= self.turn)
            if link.sample is not None:
                check(self.selection is not Selection.OFF and link.sample.last_pick <= self.turn)

    @property
    def outstanding(self) -> int:
        return sum(link.busy is not None for link in self.links)

    def _change(self, link: Link, **values) -> Pool:
        return replace(
            self,
            links=tuple(link if row.name == link.name else row for row in self.links),
            **values,
        )

    def prepare(
        self, intent: Intent, now_us: int, expires_us: int
    ) -> tuple[Pool, Assignment | None]:
        """Keep the last free shared link for risk reduction. No waiting or retries."""
        check(isinstance(intent, Intent))
        if natural(now_us) >= natural(expires_us) or now_us > intent.deadline:
            return self, None
        first = other = None
        count = len(self.links)
        urgent = intent.action is Action.CANCEL
        cursor = self.cancel_cursor if urgent else self.cursor
        for offset in range(count):
            link = self.links[(cursor + offset) % count]
            if link.online and link.busy is None and link.lane.allows(intent.action):
                if first is None:
                    first = link
                    if self.selection is Selection.OFF and (
                        link.lane is not Lane.SHARED or intent.action is Action.CANCEL
                    ):
                        break
                else:
                    other = link
                    break
        if first is None or (
            other is None and first.lane is Lane.SHARED and intent.action is not Action.CANCEL
        ):
            return self, None
        candidate = None
        chosen = first
        if self.selection is not Selection.OFF and other is not None:
            candidate = prefer(first, other, now_us, self.max_age_us, self.turn)
            if self.selection is Selection.APPLY:
                chosen = candidate
        stream = self.turn + 1
        path = Attempt(
            intent.command, self.plan, chosen.lane.value, chosen.name, chosen.generation, stream, 1
        )
        slot = Prepared(intent, path, expires_us)
        following = (self.links.index(chosen) + 1) % count
        pool = self._change(
            replace(chosen, busy=slot),
            turn=stream,
            cursor=self.cursor if urgent else following,
            cancel_cursor=following if urgent else self.cancel_cursor,
        )
        return pool, Assignment(slot, first.name, None if candidate is None else candidate.name)

    def current(self, slot: Prepared) -> Prepared | None:
        return next(
            (link.busy for link in self.links if link.name == slot.attempt.connection), None
        )

    def finish(
        self, slot: Prepared, end: End, now_us: int, *, started_us: int | None = None
    ) -> Pool:
        check(isinstance(slot, Prepared) and isinstance(end, End))
        natural(now_us)
        if self.current(slot) is not slot:
            return self
        link = next(item for item in self.links if item.busy is slot)
        sample = None
        if end is End.COMPLETE and self.selection is not Selection.OFF:
            check(natural(started_us) <= now_us)
            sample = Sample(now_us, now_us - started_us, slot.attempt.stream)
        return self._change(link.finish(end, sample))

    def reconnect(self, name: str, generation: int) -> Pool:
        """The adapter has already retired the old socket, including its pending stream."""
        prior = next((link for link in self.links if link.name == identifier(name)), None)
        check(prior is not None and natural(generation) > prior.generation)
        return self._change(Link(name, prior.lane, generation))
