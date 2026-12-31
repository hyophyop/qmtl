"""Hand off an event strategy between two installed SDKs. No live transport."""

from dataclasses import replace

from qmtl import (
    AsyncSession,
    Cross,
    Expression,
    Failure,
    Quotes,
    Recording,
    Session,
    Target,
    bid,
    boolean,
    campaign,
    choose,
    closed_bar,
    evaluate,
    explain,
    fill,
    full,
    inventory,
    is_fill,
    lots,
    minutes,
    on,
    on_either,
    op,
    partial_bid,
    quote,
    read_strategy,
    simulate,
    state,
    ticks,
    timer,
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


def aligned_outputs():
    """A missing peer holds the buy and basis while independent observations remain readable."""
    x, y = quote("X"), quote("Y")
    seen = state("seen", False)
    width = minutes("X").closed(1).range_ticks()
    calm = width <= ticks(7)
    joined = y.bid >= x.bid
    return (
        on(x)
        .aligned_inputs(y)
        .update(state("calm", False), calm)
        .update(state("joined", False), joined)
        .update(seen, x.bid >= ticks(4))
        .observe("width", width)
        .observe("probe", choose(seen.value, y.bid, ticks(-1)))
        .observe("owned", inventory("X"))
        .observe("prior", seen.value)
        .observe("basis", y.bid - x.bid)
        .choose(joined & (seen.value & calm), full(bid("buy", x.bid, lots(2))), full())
    )


def bar_age(max_age_ms=62_000):
    """Require two consecutive qualifying observations within an explicit age limit."""
    x = quote("X")
    previous = state("previous", False)
    bars = minutes("X")
    closed = bars.closed(2)
    if max_age_ms is None:
        width = closed.range_ticks()
    else:
        width = closed.allow_previous(max_age_ms=max_age_ms).range_ticks()
        assert width == op("rangeTicks@2", {"bars": bars}, {"max_age_ms": max_age_ms, "count": 2})
    ok = width <= ticks(8)
    return (
        on(x)
        .update(previous, ok)
        .choose(previous.value & ok, full(bid("buy", x.bid, lots(1))), full())
    )


def edit_state(strategy, action="state_edit"):
    """Read named parts of a saved full buy strategy before composing new ones."""
    x = quote("X")
    prev, old = strategy.update_for("previous")
    prior = strategy.output_for("buy")
    if action == "restore":
        return strategy.replace_update(prev, old).with_output("buy", prior)
    armed = state("armed", False)
    strict = old & (x.ask - x.bid >= ticks(3))
    if action == "replace_only":
        return strategy.replace_update(prev, strict)
    added = strategy.add_update(armed, prev.value & old)
    if action == "add_only":
        return added
    return added.replace_update(prev, strict).with_output("buy", choose(armed.value, prior, full()))


def reactions():
    """Keep confirmation across fills, but forget it when its quote expires."""
    x = quote("X")
    armed = state("armed", False)
    cold = state("cold", True)
    filled = state("filled", False)
    held = inventory("X") >= lots(1)
    signal = x.ask - x.bid >= ticks(5)
    on_trade = choose(held, full(), full(bid("buy", ticks(1), lots(1))))
    on_quote = choose(armed.value, full(bid("buy", x.bid, lots(2))), full())
    return (
        on(x, fill("X"), timer(100))
        .update(armed, choose(is_fill(), armed.value, signal))
        .update(cold, boolean(False))
        .update(filled, choose(is_fill(), held, filled.value))
        .choose(is_fill(), on_trade, on_quote)
        .reset_on_expiry("cold", "armed")
    )


def amount_state():
    """Use the prior bid, size and inventory, even on a quote that rewrites them."""
    x = quote("X")
    armed = state("armed", False)
    last = state("last", ticks(0))
    held = state("held", lots(0))
    clip = state("clip", lots(1))
    confirmed = armed.value & (held.value <= inventory("X"))
    desired = full(bid("buy", last.value, clip.value))
    return (
        on(x, fill("X"), timer(100))
        .update(armed, choose(is_fill(), armed.value, x.ask - x.bid >= ticks(5)))
        .update(last, choose(is_fill(), last.value, x.bid))
        .update(held, inventory("X"))
        .update(clip, lots(2))
        .update(state("trail", ticks(-1)), last.value)
        .choose(is_fill(), full(), choose(confirmed, desired, full()))
        .reset_on_expiry("last", "clip", "armed")
    )


def reconnect_target(strategy, *, preserve=False):
    """Override one part of an imported target without guessing its market."""
    bar, prior = strategy.expand().closed_target()
    if preserve:
        return bar.target(prior)
    return bar.target(choose(bar.close >= ticks(10), lots(3), prior))


def reconnect_pair(strategy, *, ttl_ms=None):
    """Keep the previous partial change when the new exception does not apply."""
    rule, previous = strategy.expand().either_change()
    if ttl_ms is None:
        return rule.emit(previous)
    x, y = rule.primary, rule.peer
    offer = partial_bid("buy", x.bid, lots(1))
    changed = choose(x.ask - y.ask >= ticks(2), offer, previous)
    return on_either(x, y, ttl_ms=ttl_ms).emit(changed)


def edit_amount(strategy):
    trail, old = strategy.update_for("trail")
    return strategy.replace_update(trail, old + ticks(1))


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


async def submit_async(profile, strategy, key, action):
    async with await AsyncSession.connect(profile) as session:
        run = await session.world("paper").submit(
            strategy, data="day1", action=action, request_id=key
        )
        return run.receipt


def perform(profile, action, source, tape, key):
    from pathlib import Path

    if action == "aligned_outputs":
        return aligned_outputs().wire()
    if action == "bar_age":
        return bar_age().wire()
    if action == "strict":
        return bar_age(None).wire()
    if action == "amount_state":
        return amount_state().wire()
    if action == "reactions":
        return reactions().wire()
    if action == "declare":
        return {"A": goal().wire(), "M": pair().wire()}
    strategy = read_strategy(Path(source).read_bytes())
    if action == "markets":
        primary, *peer = strategy.markets()
        changed = strategy.with_markets(tape, None if key == "-" else key)
        return dict(primary=primary, peer=peer[0] if peer else None, changed=changed.wire())
    if action in ("keep_target", "cap_target"):
        return reconnect_target(strategy, preserve=action == "keep_target").wire()
    if action in ("keep_pair", "change_pair", "boundary_pair"):
        lifetime = {"keep_pair": None, "change_pair": 51, "boundary_pair": 50}
        return reconnect_pair(strategy, ttl_ms=lifetime[action]).wire()
    if action == "edit_amount":
        return edit_amount(strategy).wire()
    if action == "read":
        return strategy.wire()
    if action == "explain":
        return explain(strategy)
    if action in ("check_async", "check_review_async"):
        import asyncio

        mode = campaign("joint", "pair") if action == "check_review_async" else evaluate
        return asyncio.run(submit_async(profile, strategy, key, mode))
    if action in ("restore", "add_only", "replace_only", "state_edit"):
        return edit_state(strategy, action).wire()
    if action == "one_bar":
        return strategy.window(1).wire()
    if action == "keep_confirmation":
        return strategy.reset_on_expiry("cold").wire()
    if action == "stricter":
        return stricter(strategy).wire()
    if action == "edit":
        return edit(strategy).wire()
    with Session.connect(profile) as session:
        world = session.world("paper")
        if action in ("check", "check_review"):
            mode = campaign("joint", "pair") if action == "check_review" else evaluate
            return world.submit(strategy, data="day1", action=mode, request_id=key).receipt
        if action == "recover":
            earlier = world.lookup(key)
            run = earlier.resume()
            assert run.receipt == earlier.receipt
        else:
            mode = {
                "evaluate": evaluate,
                "evaluate_local": evaluate,
                "simulate": simulate,
                "review": campaign("joint", "pair"),
            }[action]
            run = world.submit(
                strategy,
                data=Recording.read(Path(tape).read_bytes()),
                action=mode,
                placement="local" if action == "evaluate_local" else worker,
                request_id=key,
            )
        return dict(receipt=run.receipt, progress=run.result(), summary=run.summary())


if __name__ == "__main__":
    import json
    import sys

    profile, action, *arguments = sys.argv[1:]
    try:
        answer = perform(profile, action, *arguments)
    except Failure as failure:
        answer = dict(error=failure.code, port=failure.context.get("port"))
        if action in ("check", "check_async", "check_review", "check_review_async"):
            answer.update(stage=failure.stage, consumer=failure.context.get("consumer"))
    print(json.dumps(answer, sort_keys=True, separators=(",", ":")))
