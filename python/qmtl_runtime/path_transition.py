"""Pure optional path transitions. No operation opens or retires a real socket."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .market_plan import MAX_CONNECTIONS, positive
from .market_stream import Route
from .path_policy import Capacity, Change, Observed, Pool, Replacement, _check
from .path_search import Prefix, Selection, routes
from .transport import identifier, natural


def handle(path: Route) -> str:
    return f"p{path.connection}g{path.generation}"


@dataclass(frozen=True, slots=True)
class Target:
    """The recovery owner sees exactly the committed membership and version."""

    plan: int
    paths: tuple[Route, ...]
    required: frozenset[int]
    minimum: int
    ceiling: int
    exploratory: bool
    since_us: int
    minimum_stay_us: int

    def __post_init__(self):
        positive(self.plan)
        names = routes(self.paths)
        _check(isinstance(self.required, frozenset) and all(positive(n) for n in self.required))
        _check(self.required <= set(names))
        _check(positive(self.minimum) <= len(names) <= positive(self.ceiling) <= MAX_CONNECTIONS)
        _check(type(self.exploratory) is bool)
        natural(self.since_us)
        natural(self.minimum_stay_us)

    @property
    def members(self):
        return frozenset(map(handle, self.paths))


@dataclass(frozen=True, slots=True)
class Owner:
    target: Target
    pool: Pool
    limits: tuple[Capacity, ...]
    ready: frozenset[str]
    recovered: bool
    now_us: int
    issued: tuple[Route, ...] = ()

    def __post_init__(self):
        _check(isinstance(self.target, Target) and isinstance(self.pool, Pool))
        _check(isinstance(self.ready, frozenset) and self.ready <= self.pool.active)
        _check(isinstance(self.limits, tuple) and all(isinstance(l, Capacity) for l in self.limits))
        _check(len({l.scope for l in self.limits}) == len(self.limits))
        _check(type(self.recovered) is bool)
        natural(self.now_us)
        _check(isinstance(self.issued, tuple))
        # Keep the generation floor even after abort, close or target reduction.
        latest = {}
        for path in self.issued + self.target.paths:
            _check(isinstance(path, Route))
            latest[path.connection] = max(latest.get(path.connection, 0), path.generation)
        object.__setattr__(self, "issued", tuple(Route(k, v) for k, v in sorted(latest.items())))

    def refusal(self, prefix: Prefix) -> str | None:
        target = self.target
        if not target.exploratory:
            return "fixed_target"
        if target.plan != prefix.plan or target.paths != prefix.paths:
            return "stale_plan"
        if not self.recovered or not target.members <= self.ready:
            return "recovery_first"
        if not 0 <= self.now_us - prefix.cut_us <= prefix.limits.max_age_us:
            return "expired"
        if (
            prefix.cut_us < target.since_us
            or self.now_us - target.since_us < target.minimum_stay_us
        ):
            return "minimum_stay"
        budgets = {limit.scope: limit for limit in self.limits}
        if not {"slots", "attempts", "control"} <= budgets.keys():
            return "incomplete_budget"
        if budgets["slots"].used < self.pool.occupied or not all(l.fits(0) for l in self.limits):
            return "headroom"
        return None


@dataclass(frozen=True, slots=True)
class Hold:
    reason: str

    def __post_init__(self):
        identifier(self.reason)


@dataclass(frozen=True, slots=True)
class Committed:
    """New recovery target is authoritative. Losing sockets remain charged as closing."""

    owner: Owner
    retiring: frozenset[str]

    def __post_init__(self):
        _check(isinstance(self.owner, Owner))
        _check(isinstance(self.retiring, frozenset) and bool(self.retiring))
        _check(self.retiring <= self.owner.pool.closing)
        _check(self.owner.target.members <= self.owner.ready)


def _commit(owner: Owner, paths: tuple[Route, ...]) -> Committed:
    target = replace(owner.target, paths=paths, plan=owner.target.plan + 1, since_us=owner.now_us)
    losing = owner.target.members - target.members
    winning = target.members - owner.target.members
    pool = owner.pool
    updated = Pool((pool.active - losing) | winning, pool.opening - winning, pool.closing | losing)
    return Committed(
        replace(owner, target=target, pool=updated, ready=(owner.ready - losing) | winning),
        losing,
    )


def shrink(owner: Owner, selection: Selection) -> Committed | Hold:
    if refusal := owner.refusal(selection.prefix):
        return Hold(refusal)
    if not owner.target.minimum <= len(selection.chosen) < len(owner.target.paths):
        return Hold("target_size")
    if not owner.target.required <= set(routes(selection.chosen)):
        return Hold("required")
    if owner.pool.opening:
        return Hold("preparation_pending")
    return _commit(owner, selection.chosen)


@dataclass(frozen=True, slots=True)
class Overlap:
    """Immutable debit receipt for a single ready-to-prepare replacement."""

    prefix: Prefix
    remove: Route
    add: Route
    opening: Owner
    replacement: Replacement

    def __post_init__(self):
        _check(isinstance(self.opening, Owner) and isinstance(self.replacement, Replacement))
        _check(isinstance(self.prefix, Prefix) and isinstance(self.add, Route))
        _check(self.remove in self.prefix.paths)
        _check(handle(self.add) in self.opening.pool.opening)
        _check(self.replacement.candidate == handle(self.add))
        _check(self.replacement.incumbent == handle(self.remove))


@dataclass(frozen=True, slots=True)
class Subscription:
    path: Route
    joined_us: int
    first_valid_us: int | None

    def __post_init__(self):
        _check(isinstance(self.path, Route))
        natural(self.joined_us)
        if self.first_valid_us is not None:
            _check(self.joined_us <= natural(self.first_valid_us))


def _choose(owner: Owner, request: Replacement, remove: Route, first_valid=frozenset()):
    return request.decide(
        owner.pool,
        owner.limits,
        plan=owner.target.plan,
        generation=remove.generation,
        now_us=owner.now_us,
        subscribed=owner.target.members,
        first_valid=first_valid,
    )


def prepare(
    owner: Owner, prefix: Prefix, remove: Route, add: Route, costs: tuple[tuple[str, int], ...]
) -> Overlap | Hold:
    if refusal := owner.refusal(prefix):
        return Hold(refusal)
    _check(isinstance(remove, Route) and isinstance(add, Route))
    if remove not in prefix.paths or remove.connection in owner.target.required:
        return Hold("required")
    if owner.pool.opening or len(prefix.paths) >= owner.target.ceiling:
        return Hold("exploration_limit")
    if add.connection != remove.connection and add.connection in routes(prefix.paths):
        return Hold("already_member")
    if any(
        path.connection == add.connection and path.generation >= add.generation
        for path in owner.issued
    ):
        return Hold("retired")
    evidence = Observed(prefix.plan, remove.generation, prefix.cut_us, prefix.limits.max_age_us)
    request = Replacement(evidence, handle(remove), handle(add), len(prefix.paths), costs)
    choice = _choose(owner, request, remove)
    if choice.action is not Change.PREPARE:
        return Hold(choice.reason)
    charges = dict(request.costs)
    debited = tuple(replace(q, used=q.used + charges[q.scope]) for q in owner.limits)
    pool = replace(owner.pool, opening=owner.pool.opening | {handle(add)})
    opened = replace(owner, limits=debited, pool=pool, issued=owner.issued + (add,))
    return Overlap(prefix, remove, add, opened, request)


def switch(receipt: Overlap, current: Owner, subscription: Subscription | None) -> Committed | Hold:
    """Re-read after preparation. No second debit and no retirement on a failed check."""
    if refusal := current.refusal(receipt.prefix):
        return Hold(refusal)
    before = receipt.opening
    if before.target != current.target or current.now_us < before.now_us:
        return Hold("stale_plan")
    if current.pool.opening != before.pool.opening or current.issued != before.issued:
        return Hold("changed_opening")
    used = {limit.scope: limit.used for limit in current.limits}
    # Only a previously closing handle that left the pool may release a slot.
    # All attempts and control messages are spent even when a socket closes.
    for limit in before.limits:
        floor = limit.used
        if limit.scope == "slots" and before.pool.closing:
            floor -= len(before.pool.closing - current.pool.closing - current.pool.active)
        if used.get(limit.scope, -1) < floor:
            return Hold("lost_charge")
    if subscription is None:
        return Hold("waiting_subscription")
    _check(isinstance(subscription, Subscription))
    valid = subscription.first_valid_us
    if (
        subscription.path != receipt.add
        or not before.now_us <= subscription.joined_us <= current.now_us
        or (valid is not None and valid > current.now_us)
    ):
        return Hold("invalid_subscription")
    accepted = frozenset({handle(receipt.add)}) if valid is not None else frozenset()
    choice = _choose(current, receipt.replacement, receipt.remove, accepted)
    if choice.action is not Change.SWITCH:
        return Hold(choice.reason)
    updated = set(current.target.paths) - {receipt.remove} | {receipt.add}
    return _commit(current, tuple(sorted(updated, key=lambda p: p.connection)))


def close(owner: Owner, name: str) -> Owner:
    """An acknowledged close releases exactly one physical slot, never request charges."""
    if identifier(name) not in owner.pool.closing:
        return owner
    pool = replace(owner.pool, closing=owner.pool.closing - {name})
    limits = tuple(replace(q, used=q.used - 1) if q.scope == "slots" else q for q in owner.limits)
    return replace(owner, pool=pool, limits=limits)


def abort(receipt: Overlap, current: Owner) -> Owner:
    """Retire only this preparation. Never restore spent attempts or invalidate a winner."""
    name = handle(receipt.add)
    # Preparation never reuses a connection generation. Recovery may have
    # advanced another generation while this exact handle was opening.
    if name not in current.pool.opening:
        return current
    pool = current.pool
    return replace(current, pool=Pool(pool.active, pool.opening - {name}, pool.closing | {name}))
