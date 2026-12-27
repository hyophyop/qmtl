"""Conservative, offline adoption of a measured path change within a verified scope."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .market_plan import positive
from .path_policy import Observed, _check
from .transport import identifier, natural


@dataclass(frozen=True, slots=True)
class Window:
    """Matched work in one cost unit, including optional collection where enabled."""

    off: int
    observe: int
    apply: int

    def __post_init__(self):
        natural(self.off)
        natural(self.observe)
        natural(self.apply)

    @property
    def overhead(self) -> int:
        return self.observe - self.off

    @property
    def savings(self) -> int:
        return self.off - self.apply


@dataclass(frozen=True, slots=True)
class Evaluation:
    """Ceilings for each consumer, queue, resource and recovery metric are mandatory."""

    scope: str
    ceilings: tuple[tuple[str, int], ...]
    windows: int
    horizon: int | None
    setup: int
    margin: int
    minimum_stay: int

    def __post_init__(self):
        identifier(self.scope)
        _metrics(self.ceilings)
        positive(self.windows)
        natural(self.minimum_stay)
        if self.horizon is not None:
            positive(self.horizon)
        natural(self.setup)
        natural(self.margin)


def _metrics(pairs):
    _check(isinstance(pairs, tuple) and bool(pairs))
    for item in pairs:
        _check(isinstance(item, tuple) and len(item) == 2)
        identifier(item[0])
        natural(item[1])
    _check(len(dict(pairs)) == len(pairs))


@dataclass(frozen=True, slots=True)
class Evidence:
    scope: str
    observed: Observed
    consistent: bool
    reconciled: bool
    metrics: tuple[tuple[str, int], ...]

    def __post_init__(self):
        identifier(self.scope)
        _check(isinstance(self.observed, Observed))
        _check(type(self.consistent) is bool and type(self.reconciled) is bool)
        _metrics(self.metrics)

    def refusal(self, policy: Evaluation, now_us: int, plan: int, generation: int) -> str | None:
        if self.scope != policy.scope or not self.observed.current(now_us, plan, generation):
            return "stale_evidence"
        if not self.consistent:
            return "observation"
        if not self.reconciled:
            return "reconciliation"
        readings = dict(self.metrics)
        if readings.keys() != dict(policy.ceilings).keys():
            return "incomplete"
        return next((k for k, limit in policy.ceilings if readings[k] > limit), None)


class Action(str, Enum):
    KEEP = "keep"
    SWITCH = "switch"
    REJECT = "reject"
    ROLLBACK = "rollback"
    HOLD = "hold"


@dataclass(frozen=True, slots=True)
class Choice:
    action: Action
    reason: str
    gain: int | None

    def __post_init__(self):
        _check(isinstance(self.action, Action))
        identifier(self.reason)
        if self.gain is not None:
            _check(
                type(self.gain) is int
                and self.action in (Action.KEEP, Action.SWITCH, Action.ROLLBACK)
            )


def choose_plan(
    policy: Evaluation,
    windows: tuple[Window, ...],
    *,
    candidate: Evidence,
    baseline: Evidence,
    applied: bool,
    age: int,
    now_us: int,
    plan: int,
    generation: int,
) -> Choice:
    """Compare only the eligible pair. Reprice from the current configuration."""
    _check(type(applied) is bool and isinstance(windows, tuple))
    _check(all(isinstance(w, Window) for w in windows))
    natural(age)
    prior = baseline.refusal(policy, now_us, plan, generation)
    denied = candidate.refusal(policy, now_us, plan, generation)
    if denied:
        if prior:
            return Choice(Action.HOLD, denied, None)
        return Choice(Action.ROLLBACK if applied else Action.REJECT, denied, None)
    priced = policy.horizon is not None and len(windows) >= policy.windows
    if prior:
        if applied:
            return Choice(Action.KEEP, "only_eligible", None)
        # The baseline is the approved fallback. A new technique cannot start
        # unpriced, even when its safety checks pass.
        return Choice(Action.SWITCH if priced else Action.HOLD, prior, None)
    if not priced or age < policy.minimum_stay:
        return Choice(Action.KEEP, "insufficient_history", None)
    matched = windows[-policy.windows :]
    savings = min(-w.savings if applied else w.savings for w in matched)
    gain = savings * policy.horizon - policy.setup - policy.margin
    if gain <= 0:
        return Choice(Action.KEEP, "insufficient_savings", gain)
    return Choice(Action.ROLLBACK if applied else Action.SWITCH, "net_savings", gain)
