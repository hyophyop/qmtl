"""One time grid per research revision. Inputs are ordered by sequence, not submission."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum, auto
from itertools import pairwise
from operator import attrgetter

# Event spacing of bidRise@1. The kernel validates each request on that grid.
STEP_MS = 50


@dataclass(frozen=True, slots=True)
class Observation:
    seq: int
    event: int
    received: int
    applied: int
    digest: str

    def __post_init__(self):
        if any(type(v) is not int for v in (self.seq, self.event, self.received, self.applied)):
            raise ValueError("non-integer clock")
        if self.seq < 1 or not 0 <= self.event <= self.received <= self.applied:
            raise ValueError("invalid observation")

    def before(self, other: Observation) -> bool:
        return (
            self.seq < other.seq
            and other.event - self.event == (other.seq - self.seq) * STEP_MS
            and self.received <= other.received
            and self.applied <= other.applied
        )


@dataclass(frozen=True, slots=True)
class Unverified:
    seq: int


@dataclass(frozen=True, slots=True)
class Inconsistent:
    """Verified originals disagree on the edition's clock. No arrival wins."""


class Refusal(Enum):
    DAMAGED = auto()
    CONTENT = auto()
    TIME = auto()


Slot = Observation | Unverified
History = tuple[Slot, ...] | Inconsistent
position = attrgetter("seq")


def restore(claims: Iterable[Observation], checks: Mapping[int, str]) -> History:
    """Include the union. Losing either side must not free a sequence."""
    slots: dict[int, Slot] = {}
    for point in claims:
        seq = point.seq
        if checks.get(seq) == point.digest and slots.get(seq, point) == point:
            slots[seq] = point
        else:
            slots[seq] = Unverified(seq)
    for seq in checks.keys() - slots.keys():
        slots[seq] = Unverified(seq)
    ordered = tuple(sorted(slots.values(), key=position))
    known = (point for point in ordered if isinstance(point, Observation))
    if any(not x.before(y) for x, y in pairwise(known)):
        return Inconsistent()
    return ordered


@dataclass(frozen=True, slots=True)
class Admission:
    history: tuple[Slot, ...]
    additions: tuple[Observation, ...]


def evaluate(
    history: History, proposed: tuple[Observation, ...], *, committed: bool
) -> Admission | Refusal:
    """Check prior evidence first. Only new slots depend on their neighbours.

    Each window is internally valid before reaching this boundary. For a gap
    between verified rows, transitivity makes the nearest bounds sufficient.
    """
    if isinstance(history, Inconsistent):
        return Refusal.DAMAGED
    content = time = False
    additions = []
    for point in proposed:
        i = bisect_left(history, point.seq, key=position)
        left = history[i - 1] if i else None
        right = history[i] if i < len(history) else None
        if right is not None and right.seq == point.seq:
            if isinstance(right, Unverified) or (committed and right != point):
                return Refusal.DAMAGED
            content |= right != point
            continue
        if committed or isinstance(left, Unverified) or isinstance(right, Unverified):
            return Refusal.DAMAGED
        time |= left is not None and not left.before(point)
        time |= right is not None and not point.before(right)
        additions.append(point)
    if content:
        return Refusal.CONTENT
    if time:
        return Refusal.TIME
    if not additions:
        return Admission(history, ())
    extra = tuple(additions)
    if not history or history[-1].seq < extra[0].seq:
        return Admission(history + extra, extra)
    return Admission(tuple(sorted((*history, *extra), key=position)), extra)
