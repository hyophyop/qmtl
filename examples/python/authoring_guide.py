"""Give a new destination directory to evaluate day1 and save the declarations."""

import json
import sys
from pathlib import Path

from qmtl import Full, Missing, Observed, Ticks, operation


def main(folder: Path):
    folder.mkdir(mode=0o700)
    from qmtl import Quotes, Session

    project = folder / "paper"
    maker = Quotes("X", minimum=5, maximum=12, ceiling=2, lots=1)
    with Session.local(project) as session:
        world = session.world("paper")
        run = world.submit(maker, data="day1")
        result = run.wait().summary()
        print(json.dumps(result, separators=(",", ":")))

        plans, watch = declarations()
        world.register(watch)
    for name, program in plans.items():
        (folder / f"{name}.json").write_bytes(program.export())


def declarations():
    from qmtl import bid, full, inventory, lots, minutes, on, quote, ticks

    q = quote("X")
    width = minutes("X").closed(30).range_ticks()
    ok = (q.ask - q.bid >= ticks(5)) & (width <= ticks(12)) & (inventory("X") + lots(1) <= lots(2))
    maker30 = on(q).choose(ok, full(bid("buy", q.bid, lots(1))), full())

    from qmtl import state

    prev = state("previous", initial=False)
    confirmed = (
        on(q).update(prev, ok).choose(prev.value & ok, full(bid("buy", q.bid, lots(1))), full())
    )

    from qmtl import choose

    prev, old = confirmed.update_for("previous")
    prior = confirmed.output_for("buy")
    armed = state("armed", initial=False)
    edited = (
        confirmed.add_update(armed, prev.value & old)
        .replace_update(prev, old & (q.ask - q.bid >= ticks(3)))
        .with_output("buy", choose(armed.value, prior, full()))
    )

    from qmtl import Cross, Target, on_either, partial_bid

    target = Target("X", 7, 8).expand()
    cross = Cross("X", "Y", 4, 1, 100).expand()
    bar, prior = target.closed_target()
    capped = bar.target(choose(bar.close >= ticks(10), lots(3), prior))

    pair, previous = cross.either_change()
    x, y = pair.primary, pair.peer
    rule = on_either(x, y, ttl_ms=51)
    offer = partial_bid("buy", x.bid, lots(1))
    revised = rule.emit(choose(x.ask - y.ask >= ticks(2), offer, previous))

    primary, peer = revised.markets()
    swapped = revised.with_markets(peer, primary)
    moved = confirmed.with_markets("Z")

    x = quote("X")
    last = state("last", ticks(0))
    clip = state("clip", lots(1))
    ready = last.value >= ticks(1)
    prices = (
        on(x)
        .update(last, x.bid)
        .update(clip, lots(2))
        .choose(ready, full(bid("buy", last.value, clip.value)), full())
    )
    slot, old = prices.update_for("last")
    changed = prices.replace_update(slot, old + ticks(1))

    from qmtl import op

    spread = op("subtractTicks@1", {"rhs": q.bid, "lhs": q.ask}, {})
    width = op("rangeTicks@1", {"bars": minutes("X")}, {"count": 30})
    named = on(q).choose(
        (spread >= ticks(5)) & (width <= ticks(12)), full(bid("buy", q.bid, lots(1))), full()
    )

    @operation("desk.half_edge", version=1)
    def half_edge(delta: Ticks) -> Ticks:
        return Ticks(delta.value // 2)

    x, y = quote("X"), quote("Y")
    x_spread, y_spread = x.ask - x.bid, y.ask - y.bid
    edge = half_edge(x_spread - y_spread)
    edge_rule = on(x).aligned(y).choose(edge >= ticks(0), full(bid("buy", x.bid, lots(1))), full())

    @operation("desk.confirm_bid", version=1)
    def confirm_bid(previous: bool, eligible: bool, price: Ticks) -> tuple[bool, Full]:
        desired = Full.bid("buy", price, 1) if previous and eligible else Full.empty()
        return eligible, desired

    native = on(q).handle(confirm_bid, state=prev, inputs=(ok, q.bid), slots=("buy",))

    @operation("lab.watch", version=1)
    def watch(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
        if isinstance(eligible, Missing):
            return False, Full.empty()
        ok = eligible.value
        desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
        return ok, desired

    observed = on(q).handle(watch, state=prev, inputs=(ok, q.bid), slots=("buy",))

    return {
        "window": maker30,
        "confirmed": confirmed,
        "armed": edited,
        "target": target,
        "capped": capped,
        "cross": cross,
        "revised": revised,
        "swapped": swapped,
        "moved": moved,
        "prices": prices,
        "changed": changed,
        "named": named,
        "edge": edge_rule,
        "native": native,
        "observed": observed,
    }, watch


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: authoring_guide.py NEW_DIRECTORY")
    main(Path(sys.argv[1]))
