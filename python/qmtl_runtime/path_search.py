"""Bounded offline search. Suffix samples cannot enter a frozen decision."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from itertools import combinations, islice
from math import comb

from .market_plan import MAX_CONNECTIONS, positive
from .market_stream import Route
from .path_policy import _check
from .transport import Failure, natural


def routes(group: tuple[Route, ...]) -> tuple[int, ...]:
    _check(isinstance(group, tuple) and 0 < len(group) <= MAX_CONNECTIONS)
    _check(all(isinstance(path, Route) for path in group))
    names = tuple(path.connection for path in group)
    _check(names == tuple(sorted(set(names))))
    return names


@dataclass(frozen=True, slots=True)
class Event:
    """One closed event. An explicit None is a miss on a subscribed path.

    An absent route has no evidence at all and cannot be assigned a delay.
    """

    event: int
    plan: int
    due_us: int
    closed_us: int
    subscribed: tuple[Route, ...]
    delays_us: tuple[int | None, ...]

    def __post_init__(self):
        positive(self.event)
        positive(self.plan)
        _check(natural(self.closed_us) >= natural(self.due_us))
        _check(isinstance(self.delays_us, tuple))
        _check(len(routes(self.subscribed)) == len(self.delays_us))
        for delay in self.delays_us:
            if delay is not None:
                _check(natural(delay) <= self.closed_us - self.due_us)

    def read(self, selected: tuple[Route, ...]) -> tuple[int | None, ...]:
        values = dict(zip(self.subscribed, self.delays_us, strict=True))
        if not values.keys() >= set(selected):
            raise Failure("unobserved_path", stage="paths")
        return tuple(values[path] for path in selected)


@dataclass(frozen=True, slots=True)
class Limits:
    minimum_rows: int
    maximum_rows: int
    max_age_us: int
    penalty_us: int
    max_combinations: int
    max_probes: int

    def __post_init__(self):
        _check(positive(self.minimum_rows) <= positive(self.maximum_rows))
        positive(self.max_age_us)
        positive(self.penalty_us)
        positive(self.max_combinations)
        positive(self.max_probes)


def _ordered(events: tuple[Event, ...], after: int = 0):
    _check(isinstance(events, tuple))
    for row in events:
        _check(isinstance(row, Event) and row.event > after)
        after = row.event


@dataclass(frozen=True, slots=True)
class Prefix:
    """Only owner-closed events from the exact current plan and subscriptions."""

    plan: int
    paths: tuple[Route, ...]
    cut_us: int
    limits: Limits
    events: tuple[Event, ...]

    def __post_init__(self):
        positive(self.plan)
        natural(self.cut_us)
        n = len(routes(self.paths))
        _check(isinstance(self.limits, Limits))
        _ordered(self.events)
        if not self.limits.minimum_rows <= len(self.events) <= self.limits.maximum_rows:
            raise Failure("insufficient_history", stage="paths")
        _check(len(self.events) * n <= self.limits.max_probes)
        for row in self.events:
            _check(row.plan == self.plan and row.subscribed == self.paths)
            _check(0 <= self.cut_us - row.closed_us <= self.limits.max_age_us)
            _check(all(x is None or x <= self.limits.penalty_us for x in row.delays_us))

    @classmethod
    def freeze(cls, plan, paths, cut_us, limits, events):
        """Read only the bounded history ending at the cut, retaining explicit misses."""
        _check(isinstance(limits, Limits) and isinstance(events, tuple))
        natural(cut_us)
        _check(len(events) <= limits.maximum_rows)
        eligible = []
        for event in events:
            _check(isinstance(event, Event))
            if event.plan != plan or not 0 <= cut_us - event.closed_us <= limits.max_age_us:
                continue
            if not set(paths).issubset(event.subscribed):
                continue
            eligible.append(
                Event(event.event, plan, event.due_us, event.closed_us, paths, event.read(paths))
            )
        return cls(plan, paths, cut_us, limits, tuple(eligible))

    @property
    def matrix(self):
        return tuple(
            tuple(self.limits.penalty_us if v is None else v for v in e.delays_us)
            for e in self.events
        )

    def losses(self) -> tuple[int, ...]:
        """Only the fastest path can change an event minimum. Ties contribute zero."""
        losses = [0] * len(self.paths)
        for values in self.matrix:
            first = second = self.limits.penalty_us
            winner = None
            for i, delay in enumerate(values):
                if delay < first:
                    second, first, winner = first, delay, i
                elif delay < second:
                    second = delay
            if winner is not None:
                losses[winner] += second - first
        return tuple(losses)


class Method(str, Enum):
    FIXED = "fixed"
    RANDOM = "random"
    CONTRIBUTION = "contribution"


@dataclass(frozen=True, slots=True)
class Selection:
    prefix: Prefix
    chosen: tuple[Route, ...]
    method: Method
    combinations: int
    prefix_us: int

    def __post_init__(self):
        _check(isinstance(self.prefix, Prefix) and isinstance(self.method, Method))
        routes(self.chosen)
        _check(set(self.chosen) <= set(self.prefix.paths))
        positive(self.combinations)
        natural(self.prefix_us)


def _draw(draw: int | None, count: int) -> int:
    return natural(draw, upper=count - 1)


def select(
    prefix: Prefix,
    target: int,
    required: frozenset[int],
    method: Method,
    *,
    draw: int | None = None,
) -> Selection:
    """The caller supplies a uniform draw over the same eligible combinations.

    The fixed control keeps required paths and then the first paths by number.
    The exhaustive control compares only equal-width eligible subsets.
    """
    _check(isinstance(prefix, Prefix) and isinstance(method, Method))
    names = routes(prefix.paths)
    _check(isinstance(required, frozenset) and all(positive(k) for k in required))
    _check(required <= set(names) and len(required) <= positive(target) <= len(names))
    _check((method is Method.RANDOM) == (draw is not None))
    choose = target - len(required)
    free = [i for i, name in enumerate(names) if name not in required]
    fixed = tuple(i for i, name in enumerate(names) if name in required)
    count = comb(len(free), choose)
    if count > prefix.limits.max_combinations:
        raise Failure("search_limit", stage="paths")
    scored = count if method is Method.CONTRIBUTION else 1
    if scored * len(prefix.events) * target > prefix.limits.max_probes:
        raise Failure("search_limit", stage="paths")
    matrix = prefix.matrix

    def cost(indices):
        return sum(min(row[i] for i in indices) for row in matrix)

    candidates = (tuple(sorted(fixed + subset)) for subset in combinations(free, choose))
    if method is Method.CONTRIBUTION:
        price, winner = min((cost(indices), indices) for indices in candidates)
    else:
        rank = _draw(draw, count) if method is Method.RANDOM else 0
        winner = next(islice(candidates, rank, None))
        price = cost(winner)
    return Selection(prefix, tuple(prefix.paths[i] for i in winner), method, count, price)


def outgoing(
    prefix: Prefix, required: frozenset[int], method: Method, *, draw: int | None = None
) -> Route | None:
    """E1 never assigns a score to an unopened candidate."""
    _check(isinstance(prefix, Prefix) and isinstance(method, Method))
    _check(isinstance(required, frozenset) and all(positive(k) for k in required))
    _check(required <= set(routes(prefix.paths)))
    _check((method is Method.RANDOM) == (draw is not None))
    permitted = [i for i, path in enumerate(prefix.paths) if path.connection not in required]
    if not permitted or method is Method.FIXED:
        return None
    if method is Method.RANDOM:
        return prefix.paths[permitted[_draw(draw, len(permitted))]]
    losses = prefix.losses()
    return prefix.paths[min(permitted, key=losses.__getitem__)]


@dataclass(frozen=True, slots=True)
class Charges:
    arrivals_us: tuple[int | None, ...]
    misses: int
    charged_us: int


def evaluate(
    prefix: Prefix,
    chosen: tuple[Route, ...],
    suffix: tuple[Event, ...],
    *,
    preparation_us: int,
    overlap_cost_us: int,
) -> Charges:
    """Account for the chosen paths after the cut. Missing subscriptions are unknown."""
    _check(isinstance(prefix, Prefix) and bool(suffix))
    routes(chosen)
    _ordered(suffix, prefix.events[-1].event)
    setup = natural(preparation_us) + natural(overlap_cost_us)
    arrivals = []
    for row in suffix:
        _check(row.plan == prefix.plan and row.due_us > prefix.cut_us)
        delays = row.read(chosen)
        arrivals.append(min((d for d in delays if d is not None), default=None))
    paid = sum(prefix.limits.penalty_us if d is None else d for d in arrivals)
    return Charges(tuple(arrivals), arrivals.count(None), setup + paid)
