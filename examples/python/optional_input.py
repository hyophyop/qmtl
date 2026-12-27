"""A missed minute breaks confirmation, while a required price can still hold it."""

from qmtl import (
    Full,
    Missing,
    Observed,
    Ticks,
    minutes,
    on,
    operation,
    quote,
    state,
    ticks,
)


@operation("lab.watch", version=1)
def watch(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
    if isinstance(eligible, Missing):
        return False, Full.empty()
    ok = eligible.value
    desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
    return ok, desired


def guarded(handler=watch):
    q = quote("X")
    prior = state("previous", initial=False)
    width = minutes("X").closed(2).allow_previous(max_age_ms=62_000).range_ticks()
    ok = width <= ticks(8)
    return on(q).handle(handler, state=prior, inputs=(ok, q.bid), slots=("buy",))


def use_handler(profile, action):
    from qmtl import Session, explain

    with Session.connect(profile) as session:
        world = session.world("paper")
        if action == "register":
            return world.register(watch)
        if action == "read":
            handler = world.registry().handler("lab.watch", 1)
            assert handler == watch
            return explain(guarded(handler))
        raise ValueError(action)


if __name__ == "__main__":
    import json
    import sys

    from qmtl import Failure

    try:
        answer = use_handler(*sys.argv[1:])
    except Failure as failure:
        if failure.code != "unsupported_capability":
            raise
        answer = dict(stage=failure.stage, error=failure.code, context=failure.context)
    print(json.dumps(answer))
