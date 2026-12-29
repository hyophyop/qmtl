"""Check declarations against an empty paper project using only the public SDK."""

from __future__ import annotations

import json
import sys

import qmtl
from qmtl import Failure, Full, Missing, Observed, Ready, Session, Ticks, operation


def by_name(x: Ticks) -> Ticks:
    return Ticks(x.value // 2)


def required(previous: bool, eligible: bool, price: Ticks) -> tuple[bool, Full]:
    desired = Full.bid("buy", price, 1) if previous and eligible else Full.empty()
    return eligible, desired


def by_builtin(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
    if isinstance(eligible, Missing):
        return False, Full.empty()
    ok = eligible.value
    desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
    return ok, desired


def functions(Ticks, Full, Missing, isinstance):
    def half(delta: Ticks) -> Ticks:
        return Ticks(delta.value // 2)

    def confirm(previous: bool, eligible: bool, price: Ticks) -> tuple[bool, Full]:
        desired = Full.bid("buy", price, 1) if previous and eligible else Full.empty()
        return eligible, desired

    def watch(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
        if isinstance(eligible, Missing):
            return False, Full.empty()
        ok = eligible.value
        desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
        return ok, desired

    return half, confirm, watch


def extra_tick(value):
    return Ticks(value + 1)


class ExtraLot:
    @staticmethod
    def bid(slot, price, lots):
        return Full.bid(slot, price, lots + 1)

    empty = Full.empty


def outcome(result):
    current, full = result
    if full.order is None:
        return [current, ["empty"]]
    price, lots = full.order
    return [current, ["bid", "buy", price.value, lots]]


def verify(world, case):
    data, want = case["input"], case["expected"]
    previous, current = data["both"]
    price = Ticks(data["price"])
    changed = (
        functions(extra_tick, Full, Missing, isinstance)[0],
        functions(Ticks, ExtraLot, Missing, isinstance)[1],
        functions(Ticks, Full, Ready, isinstance)[2],
    )
    direct = [
        changed[0](Ticks(data["edge"])).value,
        outcome(changed[1](previous, current, price)),
        outcome(changed[2](previous, Ready(current), price)),
    ]
    assert direct == want["direct_with_alias"]
    before = world.registry()
    declarations = [operation(name, version=v) for name, v, _, _ in data["programs"]]
    for declare, source in zip(declarations, changed, strict=True):
        try:
            world.register(declare(source))
        except Failure as err:
            assert [err.code, err.stage, err.context["port"]] == want["rejected"]["python"]
        else:
            raise AssertionError("A different computation was accepted")
    assert world.registry() == before
    assert len(world.requests()) == want["requests_on_rejection"]

    sources = functions(Ticks, Full, Missing, isinstance)
    recipes = [declare(source) for declare, source in zip(declarations, sources, strict=True)]
    bindings = [world.register(recipe) for recipe in recipes]
    registry = world.registry()
    assert [registry.unary(*data["programs"][0][:2])] + [
        registry.handler(*p[:2]) for p in data["programs"][1:]
    ] == recipes
    assert not world.requests()
    return {"bindings": bindings, "results": calculate(qmtl, recipes, data)}


def calculate(sdk, recipes, data):
    price = sdk.Ticks(data["price"])
    half, confirm, watch = recipes
    flags = (False, True)
    observations = (sdk.Ready(False), sdk.Ready(True), sdk.Missing(data["missing"][2]))
    return [
        [half(sdk.Ticks(x)).value for x in data["ticks"]],
        [outcome(confirm(p, c, price)) for p in flags for c in flags],
        [outcome(watch(p, c, price)) for p in flags for c in observations],
    ]


if __name__ == "__main__":
    with Session.connect(sys.argv[1]) as session:
        print(json.dumps(verify(session.world("paper"), json.load(sys.stdin))))
