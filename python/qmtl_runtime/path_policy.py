"""Pure admission and revalidation of optional physical path changes.

Inputs are observations of the pool owner, never a grant to send or trade.
Required recovery uses its own allowance and never consults the cost model.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .market_plan import positive
from .transport import Failure, identifier, natural


def _check(condition: bool):
    if not condition:
        raise Failure("invalid_input", stage="paths")


@dataclass(frozen=True, slots=True)
class Capacity:
    """One aggregate or preallocated limit, including protected headroom."""

    scope: str
    limit: int
    used: int
    reserved: int

    def __post_init__(self):
        identifier(self.scope)
        natural(self.limit)
        natural(self.used)
        natural(self.reserved)

    def fits(self, additional: int) -> bool:
        return self.used + natural(additional) + self.reserved <= self.limit


@dataclass(frozen=True, slots=True)
class Observed:
    """Version and maximum age of an observation from a subscribed path."""

    plan: int
    generation: int
    sampled_us: int
    max_age_us: int

    def __post_init__(self):
        positive(self.plan)
        positive(self.generation)
        natural(self.sampled_us)
        positive(self.max_age_us)

    def current(self, now_us: int, plan: int, generation: int) -> bool:
        age = natural(now_us) - self.sampled_us
        return (
            self.plan == positive(plan)
            and self.generation == positive(generation)
            and 0 <= age <= self.max_age_us
        )


@dataclass(frozen=True, slots=True)
class Pool:
    """Count each physical handle once across shared readers and lifecycle phases."""

    active: frozenset[str]
    opening: frozenset[str]
    closing: frozenset[str]

    def __post_init__(self):
        for group in (self.active, self.opening, self.closing):
            _check(isinstance(group, frozenset))
            for key in group:
                identifier(key)
        _check(
            self.active.isdisjoint(self.opening | self.closing)
            and self.opening.isdisjoint(self.closing)
        )

    @property
    def occupied(self) -> int:
        return len(self.active) + len(self.opening) + len(self.closing)


class Change(str, Enum):
    PREPARE = "prepare"
    SWITCH = "switch"
    WAIT = "wait"


@dataclass(frozen=True, slots=True)
class PlanChoice:
    action: Change
    reason: str


@dataclass(frozen=True, slots=True)
class Replacement:
    """Only one-for-one replacements of fixed targets. No promotion while unready."""

    evidence: Observed
    incumbent: str
    candidate: str
    target: int
    costs: tuple[tuple[str, int], ...]

    def __post_init__(self):
        _check(isinstance(self.evidence, Observed))
        _check(identifier(self.incumbent) != identifier(self.candidate))
        positive(self.target)
        _check(isinstance(self.costs, tuple) and bool(self.costs))
        for entry in self.costs:
            _check(isinstance(entry, tuple) and len(entry) == 2)
            identifier(entry[0])
            positive(entry[1])
        _check(len(dict(self.costs)) == len(self.costs) and dict(self.costs).get("slots") == 1)

    def decide(
        self,
        pool: Pool,
        limits: tuple[Capacity, ...],
        *,
        plan: int,
        generation: int,
        now_us: int,
        subscribed: frozenset[str],
        first_valid: frozenset[str],
    ) -> PlanChoice:
        if not self.evidence.current(now_us, plan, generation):
            return PlanChoice(Change.WAIT, "stale_evidence")
        if (
            not subscribed <= pool.active
            or len(subscribed) != self.target
            or self.incumbent not in subscribed
            or self.candidate in pool.active | pool.closing
        ):
            return PlanChoice(Change.WAIT, "fixed_target")
        charges = dict(self.costs)
        if len(limits) != len(charges) or {q.scope for q in limits} != charges.keys():
            return PlanChoice(Change.WAIT, "incomplete_budget")
        # Charge a candidate only at preparation. Re-read aggregate usage, including
        # the candidate's already debited attempts and opening slot, before switching.
        opening = self.candidate in pool.opening
        for q in limits:
            if q.scope == "slots" and pool.occupied > q.used:
                return PlanChoice(Change.WAIT, "unaccounted_slots")
            if not q.fits(0 if opening else charges[q.scope]):
                return PlanChoice(Change.WAIT, q.scope)
        if not opening:
            return PlanChoice(Change.PREPARE, "overlap")
        if self.candidate not in first_valid:
            return PlanChoice(Change.WAIT, "waiting_input")
        return PlanChoice(Change.SWITCH, "ready")
