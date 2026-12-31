"""Operator replay over a frozen path selection. No network or dispatch API."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, replace

from .market_plan import positive, symbol
from .market_stream import Hold as Conflict, Pick, Quote, Reason, Route, choose
from .path_policy import Capacity, Pool, _check
from .path_search import Event, Limits, Method, Prefix, select
from .path_transition import (
    Hold, Overlap, Owner, Subscription, Target, abort, close, handle, prepare, switch,
)
from .transport import Failure, fields, identifier, natural


_CHARGES = (("slots", 1), ("attempts", 1), ("control", 1))


@dataclass(frozen=True, slots=True)
class _Basis:
    name: str
    session: str
    ttl: int
    prefix: Prefix
    cost: int


@dataclass(frozen=True, slots=True)
class _Opening:
    receipt: Overlap
    joined: int | None = None


@dataclass(frozen=True, slots=True)
class _State:
    basis: _Basis
    owner: Owner
    opening: _Opening | None = None
    picks: tuple[Pick, ...] = ()
    conflict: int | None = None

    def prior(self, update: int):
        i = bisect_left(self.picks, update, key=lambda x: x.quote.update)
        if i < len(self.picks) and self.picks[i].quote.update == update:
            return self.picks[i].quote
        return None

    def frame(self, outcome: str) -> dict:
        latest = self.picks[-1] if self.picks else None
        expiry = latest.received_us + self.basis.ttl if latest else None
        return {
            "outcome": outcome, "plan": self.owner.target.plan, "cost_us": self.basis.cost,
            "target": [[r.connection, r.generation] for r in self.owner.target.paths],
            "opening": sorted(self.owner.pool.opening), "closing": sorted(self.owner.pool.closing),
            "issued": [handle(r) for r in self.owner.issued], "occupied": self.owner.pool.occupied,
            "used": {c.scope: c.used for c in self.owner.limits},
            "joined_us": self.opening.joined if self.opening else None,
            "selected": len(self.picks), "latest": latest.wire() if latest else None,
            "expires_us": expiry, "conflict": self.conflict,
            "fresh": self.conflict is None and expiry is not None and self.owner.now_us < expiry,
            "trade": False,
        }


def _route(row):
    _check(isinstance(row, list) and len(row) == 2)
    return Route(*row)


def _budget(name, values):
    _check(isinstance(values, list) and len(values) == 3)
    return Capacity(name, *values)


def _begin(plan: dict) -> _State:
    fields(plan, {
        "symbol", "session", "ttl_us", "plan", "cut_us", "paths", "events", "max_age_us",
        "penalty_us", "method", "target", "minimum", "ceiling", "required", "exploratory",
        "since_us", "minimum_stay_us", "limits",
    })
    _check(plan["method"] == Method.CONTRIBUTION.value)
    _check(all(isinstance(plan[key], list) for key in ("paths", "events", "required")))
    paths = tuple(_route(pair) for pair in plan["paths"])
    required = frozenset(positive(n) for n in plan["required"])
    _check(len(required) == len(plan["required"]))
    events = []
    for values in plan["events"]:
        _check(isinstance(values, list) and len(values) == 4 and isinstance(values[3], list))
        seq, due, closed, delays = values
        events.append(Event(seq, plan["plan"], due, closed, paths, tuple(delays)))
    limits = Limits(6, 64, plan["max_age_us"], plan["penalty_us"], 70, 65536)
    prefix = Prefix(plan["plan"], paths, plan["cut_us"], limits, tuple(events))
    choice = select(prefix, plan["target"], required, Method.CONTRIBUTION)
    target = Target(
        prefix.plan, choice.chosen, required, plan["minimum"], plan["ceiling"],
        plan["exploratory"], plan["since_us"], plan["minimum_stay_us"],
    )
    _check(target.since_us <= prefix.cut_us)
    budgets = fields(plan["limits"], {name for name, _ in _CHARGES})
    pool = Pool(target.members, frozenset(), frozenset())
    charges = tuple(_budget(key, budgets[key]) for key, _ in _CHARGES)
    _check(all(q.fits(0) for q in charges) and budgets["slots"][1] >= pool.occupied)
    # All prior observations contribute generation floors, even when a route
    # did not survive selection. Future candidates get no historical score.
    owner = Owner(target, pool, charges, target.members, True, prefix.cut_us, issued=paths)
    active = Prefix.freeze(prefix.plan, target.paths, prefix.cut_us, limits, prefix.events)
    basis = _Basis(symbol(plan["symbol"]), identifier(plan["session"]), positive(plan["ttl_us"]),
                   active, choice.prefix_us)
    return _State(basis, owner)


def _abandon(state, why):
    if state.opening is None:
        return state, why
    retired = abort(state.opening.receipt, state.owner)
    return replace(state, owner=retired, opening=None), why


def _receive(state: _State, path: Route, order: int, received: int, raw):
    owner, opening = state.owner, state.opening
    _check(natural(received) <= owner.now_us)
    warming = opening is not None and opening.receipt.add == path
    if not warming and handle(path) not in owner.ready:
        return state, "retired"
    if warming and (opening.joined is None or received < opening.joined):
        return state, "waiting_subscription"
    try:
        quote = Quote.parse(raw)
        _check(quote.name == state.basis.name)
        copy = Pick(quote, path, state.basis.session, order, received, owner.now_us)
    except Failure:
        return state, "invalid"
    if state.conflict is not None:
        return state, "held"
    current = state.picks[-1].quote.update if state.picks else None
    result = choose(copy, active=path, session=state.basis.session,
                    position=current, previous=state.prior(quote.update))
    if isinstance(result, Conflict):
        return _abandon(replace(state, conflict=quote.update), "conflict")
    if result is Reason.OLD or (warming and current is not None and quote.update < current):
        return state, "stale"
    label = ""
    if warming:
        if owner.now_us >= received + state.basis.ttl:
            return state, "expired_copy"
        proof = Subscription(path, opening.joined, received)
        commit = switch(opening.receipt, owner, proof)
        if isinstance(commit, Hold):
            return _abandon(state, commit.reason)
        state = replace(state, owner=commit.owner, opening=None)
        label = "switched_"
    if result is Reason.DUPLICATE:
        return state, label + "duplicate"
    _check(isinstance(result, Pick))
    return replace(state, picks=state.picks + (result,)), label + "selected"


def _step(state: _State, ordinal: int, event):
    _check(isinstance(event, list) and len(event) >= 2)
    now = natural(event[1])
    _check(now >= state.owner.now_us)
    owner = replace(state.owner, now_us=now)
    state = replace(state, owner=owner)
    opening = state.opening
    match event:
        case ["quote", _, connection, generation, received, raw]:
            return _receive(state, Route(connection, generation), ordinal, received, raw)
        case ["prepare", _, a, old, b, new]:
            if state.conflict is not None:
                return state, "held"
            receipt = prepare(owner, state.basis.prefix, Route(a, old), Route(b, new), _CHARGES)
            if isinstance(receipt, Hold):
                return state, receipt.reason
            return replace(state, owner=receipt.opening, opening=_Opening(receipt)), "preparing"
        case ["join", _, connection, generation]:
            path = Route(connection, generation)
            if opening is None or opening.receipt.add != path:
                return state, "retired"
            if opening.joined is not None:
                return state, "duplicate"
            return replace(state, opening=replace(opening, joined=now)), "joined"
        case ["close", _, connection, generation]:
            after = close(owner, handle(Route(connection, generation)))
            return replace(state, owner=after), "duplicate" if after is owner else "closed"
        case ["abort", _, connection, generation]:
            path = Route(connection, generation)
            if opening is None or opening.receipt.add != path:
                return state, "retired"
            return _abandon(state, "aborted")
        case ["limit", _, scope, maximum]:
            _check(identifier(scope) in {q.scope for q in owner.limits})
            limits = tuple(replace(c, limit=maximum) if c.scope == scope else c for c in owner.limits)
            changed = replace(state, owner=replace(owner, limits=limits))
            if opening is not None and not all(q.fits(0) for q in limits):
                return _abandon(changed, "headroom")
            return changed, "limit"
        case _:
            raise Failure("invalid_input", stage="paths")


def replay(plan: dict, events: list) -> list[dict]:
    """Rebuild the operator view at each durable cut, retaining original picks."""
    _check(isinstance(events, list))
    if len(events) > 256:
        raise Failure("buffer_limit", stage="paths")
    state = _begin(plan)
    frames = []
    for i, event in enumerate(events, 1):
        state, outcome = _step(state, i, event)
        frames.append(state.frame(outcome))
    return frames
