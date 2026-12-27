"""Offline M13 E1/E2/E6 exercise. No venue, host, socket or OS changes."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import replace
from ipaddress import ip_address
from pathlib import Path
from random import Random

from qmtl_runtime.market_stream import Route
from qmtl_runtime.path_address import Endpoint, Resolution, Role, Score, candidate
from qmtl_runtime.path_policy import Capacity, Observed, Pool
from qmtl_runtime.path_search import (
    Event,
    Limits,
    Method,
    Prefix,
    evaluate,
    outgoing,
    routes,
    select,
)
from qmtl_runtime.path_transition import (
    Committed,
    Hold,
    Overlap,
    Owner,
    Subscription,
    Target,
    prepare,
    shrink,
    switch,
)
from qmtl_runtime.path_trial import TECHNIQUES, Load

FIXTURE = Path(__file__).resolve().parents[1] / "contracts" / "fixtures" / "path_experiments.json"
COSTS = (("slots", 1), ("attempts", 1), ("control", 1))
SEED = 1317
CUT = 1000


def prefix(data, members=None):
    population = tuple(Route(k, 1) for k in data["paths"])
    events = tuple(
        Event(i, 1, CUT - 100, CUT, population, tuple(row))
        for i, row in enumerate(data["prefix_us"], 1)
    )
    limits = Limits(6, 64, data["max_age_us"], data["missing_penalty_us"], 70, 65536)
    return Prefix.freeze(1, members if members is not None else population, CUT, limits, events)


def suffix(data, frozen, members, changed=True):
    paths = tuple(Route(k, 1) for k in data["paths"])
    events = tuple(
        Event(len(data["prefix_us"]) + i, 1, CUT + 100 * i, CUT + 100 * i + 100, paths, tuple(row))
        for i, row in enumerate(data["suffix_us"], 1)
    )
    result = evaluate(
        frozen,
        members,
        events,
        preparation_us=data["preparation_us"] if changed else 0,
        overlap_cost_us=data["overlap_cost_us"] if changed else 0,
    )
    return dict(
        arrivals_us=list(result.arrivals_us), misses=result.misses, charged_us=result.charged_us
    )


def owner(data, frozen, row=None):
    if row is None:
        n = len(frozen.paths)
        row = True, True, 0, n, n + 2, 2, 2, True, False, False
    same, fresh, age, occupied, limit, attempts, control, recovered, _, _ = row
    members = list(frozen.paths)
    if not fresh:
        members[-1] = replace(members[-1], generation=2)
    target = Target(
        1 if same else 2,
        tuple(members),
        frozenset(data["required"]),
        data["minimum"],
        8,
        True,
        0,
        100,
    )
    reserve = data["reserved"]
    budgets = (
        Capacity("slots", limit, occupied, reserve["slots"]),
        Capacity("attempts", attempts, 0, reserve["attempts"]),
        Capacity("control", control, 0, reserve["control"]),
    )
    pending = frozenset(f"closing{i}" for i in range(occupied - len(members)))
    pool = Pool(target.members, frozenset(), pending)
    return Owner(target, pool, budgets, target.members, recovered, CUT + age)


def _replace(owner, frozen, removed):
    # Identity is fixed before the suffix. Path 7 contributes no pre-subscription score.
    return prepare(owner, frozen, removed, Route(7, 1), COSTS)


def _recheck(data, frozen, row):
    prior = owner(data, frozen, row)
    stage = _replace(prior, frozen, frozen.paths[0])
    if isinstance(stage, Hold):
        return "hold"
    joined, valid = row[-2:]
    if not joined:
        return "prepare"
    proof = Subscription(stage.add, prior.now_us, prior.now_us if valid else None)
    action = switch(stage, stage.opening, proof)
    if isinstance(action, Committed):
        return "switch"
    return "wait" if action.reason == "waiting_input" else "hold"


def address(row):
    same, verified, role, current, scored, spare, first, setup = row
    host = Endpoint("market.example", Role.MARKET)
    endpoint = Endpoint(
        host.hostname if same else "other.example", Role.MARKET if role else Role.ORDER
    )
    ip = ip_address("192.0.2.1")
    dns = Resolution(host, frozenset({ip}), 0, 11 if current else 10)
    score = Score(
        endpoint,
        ip,
        host.hostname if verified else None,
        Observed(1, 1, 0, 10 if scored else 9),
        first,
        setup,
    )
    return candidate(
        host,
        dns,
        score,
        Capacity("attempts", 2 if spare else 1, 0, 1),
        reconnect=True,
        plan=1,
        generation=1,
        now_us=10,
    )


def replacement_controls(data, frozen, *, all_draws=False):
    current = owner(data, frozen)
    rows = []
    n = len(frozen.paths) - len(current.target.required)
    if all_draws:
        arms = [(Method.RANDOM, i) for i in range(n)]
    else:
        arms = [
            (Method.FIXED, None),
            (Method.RANDOM, Random(SEED).randrange(n)),
            (Method.CONTRIBUTION, None),
        ]
    for method, draw in arms:
        removed = outgoing(frozen, current.target.required, method, draw=draw)
        chosen = current.target.paths
        if removed is not None:
            receipt = _replace(current, frozen, removed)
            if not isinstance(receipt, Overlap):
                raise ValueError(receipt.reason)
            arrival = current.now_us + data["preparation_us"]
            ready = replace(receipt.opening, now_us=arrival)
            updated = switch(receipt, ready, Subscription(receipt.add, arrival, arrival))
            if not isinstance(updated, Committed):
                raise ValueError(updated.reason)
            chosen = updated.owner.target.paths
        rows.append(
            dict(
                method=method.value,
                draw=draw,
                removed=removed.connection if removed else None,
                paths=routes(chosen),
                suffix=suffix(data, frozen, chosen, removed is not None),
            )
        )
    return rows


def subsets(data, frozen, required):
    rows = []
    for width in data["targets"]:
        fixed = select(frozen, width, required, Method.FIXED)
        draw = Random(SEED + width).randrange(fixed.combinations)
        for method in Method:
            rank = draw if method is Method.RANDOM else None
            plan = select(frozen, width, required, method, draw=rank)
            result = shrink(owner(data, frozen), plan)
            rows.append(
                dict(
                    target=width,
                    method=method.value,
                    draw=rank,
                    combinations=plan.combinations,
                    paths=routes(plan.chosen),
                    prefix_us=plan.prefix_us,
                    suffix=suffix(data, frozen, plan.chosen, width != len(frozen.paths)),
                    transition="committed" if isinstance(result, Committed) else result.reason,
                    field_evidence="unmeasured",
                )
            )
    return rows


def uniform_controls(data, frozen, reduced, required):
    """Exact cost distribution of a uniform draw, not a choice from suffix results."""

    def distribution(samples):
        outcomes = Counter(sample["charged_us"] for sample in samples)
        return dict(
            count=len(samples),
            charged_us=dict(sorted(outcomes.items())),
            any_miss=sum(bool(sample["misses"]) for sample in samples),
        )

    swaps = replacement_controls(data, reduced, all_draws=True)
    controls = {}
    for width in data["targets"]:
        n = select(frozen, width, required, Method.FIXED).combinations
        choices = [select(frozen, width, required, Method.RANDOM, draw=k).chosen for k in range(n)]
        controls[str(width)] = distribution(
            [suffix(data, frozen, paths, width != len(frozen.paths)) for paths in choices]
        )
    return dict(replacement=distribution([row["suffix"] for row in swaps]), subsets=controls)


def study():
    data = json.loads(FIXTURE.read_text())["input"]
    frozen = prefix(data)
    required = frozenset(data["required"])
    width = data["target"]
    best = select(frozen, width, frozenset(), Method.CONTRIBUTION)
    locked = select(frozen, width, required, Method.CONTRIBUTION)
    reduced = prefix(data, locked.chosen)
    result = dict(
        combinations=[best.combinations, locked.combinations],
        loss_if_removed_us=list(frozen.losses()),
        best_six=list(routes(best.chosen)),
        best_six_cost_us=best.prefix_us,
        with_required=list(routes(locked.chosen)),
        with_required_cost_us=locked.prefix_us,
        required_suffix=suffix(data, frozen, locked.chosen),
        recheck=[_recheck(data, reduced, row) for row in data["recheck"]],
        address_candidate=[address(row) for row in data["address"]],
        field_evidence=["unmeasured" for _ in data["targets"]],
        automatic_application=False,
    )
    return dict(
        result=result,
        seed=SEED,
        scope="synthetic_fixed_recording",
        techniques={
            name: dict(cause=item.bottleneck, guard=item.guard, evidence="unmeasured")
            for name, item in TECHNIQUES.items()
        },
        physical=[
            dict(
                paths=width,
                target_region="Tokyo" if width == 6 else None,
                load=load.value,
                evidence="unmeasured",
                consumers=None,
                peer=None,
                resources=None,
                rollback=None,
            )
            for width in data["targets"]
            for load in Load
        ],
        uniform=uniform_controls(data, frozen, reduced, required),
        replacements=replacement_controls(data, reduced),
        subsets=subsets(data, frozen, required),
    )


if __name__ == "__main__":
    print(json.dumps(study(), sort_keys=True, indent=2))
