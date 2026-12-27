"""Hand off an event strategy between two installed SDKs. No live transport."""

from dataclasses import replace

from qmtl import (
    Cross,
    Expression,
    Failure,
    Quotes,
    Recording,
    Session,
    Target,
    campaign,
    choose,
    closed_bar,
    evaluate,
    lots,
    on_either,
    partial_bid,
    quote,
    read_strategy,
    simulate,
    ticks,
    unchanged,
    worker,
)


def goal():
    bar = closed_bar("X")
    rule = bar.target(choose(bar.close >= ticks(9), lots(8), lots(0)))
    assert rule == Target("X", 9, 8).expand()
    return rule


def pair():
    x, y = quote("X"), quote("Y")
    gap = (x.ask - x.bid) - (y.ask - y.bid)
    rule = on_either(x, y, ttl_ms=100).choose(
        gap >= ticks(2), partial_bid("buy", x.bid, lots(1)), unchanged()
    )
    assert rule == Cross("X", "Y", 2, 1, 100).expand()
    return rule


def edit(strategy):
    if isinstance(strategy, Quotes) and strategy.operation is not None:
        # Change the clamp, preserving both operands, the name and its revision.
        subtract = strategy.operation.ticks
        edge, clamp = subtract.args
        assert subtract.op == "subtract" and clamp.op == "max"
        adjusted = Expression("subtract", (edge, replace(clamp, op="min")))
        return replace(strategy, operation=replace(strategy.operation, ticks=adjusted))
    expanded = strategy.expand()
    if expanded == goal():
        return expanded.with_target_fallback(lots(1))
    if expanded == pair():
        return expanded.offset_bids(ticks(1))
    raise ValueError("Expected the goal, pair or observed edge example")


def stricter(strategy):
    expanded = strategy.expand()
    if expanded == goal():
        return expanded.with_condition(closed_bar("X").close >= ticks(10))
    if expanded == pair():
        x, y = quote("X"), quote("Y")
        return expanded.with_condition((x.ask - x.bid) - (y.ask - y.bid) >= ticks(3))
    raise ValueError("Expected the goal or pair example")


def perform(profile, action, source, tape, key):
    from pathlib import Path

    if action == "declare":
        return {"A": goal().wire(), "M": pair().wire()}
    strategy = read_strategy(Path(source).read_bytes())
    if action == "read":
        return strategy.wire()
    if action == "stricter":
        return stricter(strategy).wire()
    if action == "edit":
        return edit(strategy).wire()
    with Session.connect(profile) as session:
        world = session.world("paper")
        if action == "recover":
            earlier = world.lookup(key)
            run = earlier.resume()
            assert run.receipt == earlier.receipt
        else:
            mode = {
                "evaluate": evaluate,
                "simulate": simulate,
                "review": campaign("joint", "pair"),
            }[action]
            run = world.submit(
                strategy,
                data=Recording.read(Path(tape).read_bytes()),
                action=mode,
                placement=worker,
                request_id=key,
            )
        return dict(receipt=run.receipt, progress=run.result(), summary=run.summary())


if __name__ == "__main__":
    import json
    import sys

    try:
        answer = perform(*sys.argv[1:])
    except Failure as failure:
        answer = dict(error=failure.code, port=failure.context.get("port"))
    print(json.dumps(answer, sort_keys=True, separators=(",", ":")))
