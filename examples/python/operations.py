"""Exchange portable recipes, including their names and versions, with Rust."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from qmtl import (
    Full,
    Recording,
    Session,
    Ticks,
    bid,
    full,
    inventory,
    lots,
    minutes,
    on,
    op,
    operation,
    quote,
    read_strategy,
    simulate,
    state,
    ticks,
    worker,
)


@operation("desk.half_edge", version=1)
def half_edge(delta: Ticks) -> Ticks:
    return Ticks(delta.value // 2)


@operation("desk.confirm_bid", version=1)
def confirm_bid(previous: bool, eligible: bool, price: Ticks) -> tuple[bool, Full]:
    desired = Full.bid("buy", price, 1) if previous and eligible else Full.empty()
    return eligible, desired


@operation("lab.third", version=1)
def third(delta: Ticks) -> Ticks:
    return Ticks(delta.value // 3)


@operation("lab.confirm", version=1)
def two(previous: bool, eligible: bool, price: Ticks) -> tuple[bool, Full]:
    desired = Full.bid("buy", price, 2) if previous and eligible else Full.empty()
    return eligible, desired


def repeated():
    """Two consumers of the same edge at one observation."""
    x = quote("X")
    prev = state("previous", False)
    ok = half_edge((x.ask - x.bid) + ticks(1)) >= ticks(3)
    return on(x).update(prev, ok).choose(prev.value & ok, full(bid("buy", x.bid, lots(1))), full())


def handler(f=confirm_bid):
    q = quote("X")
    width = minutes("X").closed(30).range_ticks()
    ok = (q.ask - q.bid >= ticks(5)) & (width <= ticks(12)) & (inventory("X") + lots(1) <= lots(2))
    prev = state("previous", initial=False)
    return on(q).handle(f, state=prev, inputs=(ok, q.bid), slots=("buy",))


def pair(f=half_edge):
    x = quote("X")
    y = quote("Y")
    delta = op("subtractTicks@1", {"rhs": y.ask - y.bid, "lhs": x.ask - x.bid}, {})
    edge = op(f, {"delta": delta}, {})
    return on(x).aligned(y).choose(edge >= ticks(0), full(bid("buy", x.bid, lots(1))), full())


NAMES = ("half", "one", "third", "two")


def main(profile, action, folder, key):
    root = Path(folder)
    if action == "sharing":
        return repeated().share_calls().wire()
    if action == "separate":
        return read_strategy((root / "shared").read_bytes()).separate_calls().wire()
    rules = [pair(), handler(), pair(third), handler(two)]
    if action == "write":
        for name, program in zip(NAMES, rules, strict=True):
            (root / name).write_bytes(program.export())
        return {"saved": 4}
    if action == "vectors":
        xs = json.loads((root / "arguments").read_bytes())
        return {
            "half": [half_edge(Ticks(x)).value for x in xs],
            "third": [third(Ticks(x)).value for x in xs],
        }
    with Session.connect(profile) as s:
        w = s.world("paper")
        if action == "register":
            return {"builds": [w.register(third), w.register(two)]}
        if action == "resume":
            run = w.lookup(key).resume()
            return {"run": run.run, "result": run.result()}
        if action == "pause":
            run = w.submit(handler(two), action=simulate, request_id=key)
            return {"run": run.run, "result": run.result()}
        registry = w.registry()
        assert [
            pair(registry.unary("desk.half_edge", 1)),
            handler(registry.handler("desk.confirm_bid", 1)),
            pair(registry.unary("lab.third", 1)),
            handler(registry.handler("lab.confirm", 1)),
        ] == rules
        books = Recording.read((root / "books").read_bytes())
        results = []
        for i, (name, rule) in enumerate(zip(NAMES, rules, strict=True)):
            program = read_strategy((root / name).read_bytes())
            assert program == rule
            run = w.submit(
                program,
                data="day1" if i % 2 else books,
                request_id=f"{key}{i}",
                action=simulate,
                placement=worker,
            )
            results.append(dict(graph=run.receipt["graph"], result=run.result()))
        return {"results": results}


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:])))
