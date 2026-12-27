"""Build without a session, exchange with Rust, then inspect one recording."""

from __future__ import annotations

from qmtl import (
    Quotes,
    bid,
    full,
    inventory,
    lots,
    minutes,
    on,
    op,
    quote,
    state,
    ticks,
)


def named(count=30, *, reverse=False):
    """Build the same condition using named inputs, including reverse binding order."""
    q = quote("X")
    lhs, rhs = (q.bid, q.ask) if reverse else (q.ask, q.bid)
    spread = op("subtractTicks@1", {"rhs": rhs, "lhs": lhs}, {})
    width = op("rangeTicks@1", {"bars": minutes("X")}, {"count": count})
    held = op("add@1", {"rhs": lots(1), "lhs": inventory("X")}, {})
    wide = op("ge@1", {"lhs": spread, "rhs": ticks(5)}, {})
    calm = op("le@1", {"rhs": ticks(12), "lhs": width}, {})
    room = op("le@1", {"lhs": held, "rhs": lots(2)}, {})
    market = op("and@1", {"rhs": calm, "lhs": wide}, {})
    ok = op("and@1", {"lhs": market, "rhs": room}, {})
    return on(q).choose(ok, full(bid("buy", q.bid, lots(1))), full())


def rules():
    q = quote("X")
    width = minutes("X").closed(30).range_ticks()
    ok = (q.ask - q.bid >= ticks(5)) & (width <= ticks(12)) & (inventory("X") + lots(1) <= lots(2))
    wanted = full(bid("buy", q.bid, lots(1)))
    maker30 = on(q).choose(ok, wanted, full())
    prev = state("previous", initial=False)
    confirmed = on(q).update(prev, ok).choose(prev.value & ok, wanted, full())
    maker = Quotes("X", minimum=5, maximum=12, ceiling=2, lots=1)
    assert maker.window(30) == maker30 and maker.expand() == maker30.window(60)
    bound = named()
    assert bound == maker30
    return maker, bound, confirmed


if __name__ == "__main__":
    import json
    from pathlib import Path
    from sys import argv

    from qmtl import Failure, Session, read_strategy, simulate, worker

    profile, action, directory, key = argv[1:]
    root = Path(directory)
    if action == "write":
        for name, rule in zip(("maker", "maker30", "confirmed"), rules(), strict=True):
            (root / name).write_bytes(rule.export())
        print(json.dumps({"saved": 3}))
    else:
        maker, short, confirmed = (
            read_strategy((root / name).read_bytes()) for name in ("maker", "maker30", "confirmed")
        )
        assert (maker, short, confirmed) == rules()
        with Session.connect(profile) as session:
            world = session.world("paper")
            if action == "named":
                run = world.submit(short, request_id=key)
                assert world.submit(named(), request_id=key).receipt == run.receipt
                for changed in (named(60), named(reverse=True)):
                    try:
                        world.submit(changed, request_id=key)
                    except Failure as exc:
                        if exc.code != "request_conflict":
                            raise
                    else:
                        raise AssertionError("changed graph reused the request")
                assert world.lookup(key).receipt == run.receipt
                gap = world.submit(short, data="gap").result()
                print(
                    json.dumps(
                        {
                            "receipt": run.receipt,
                            "signals": [r["intent"] for r in run.result()["rows"]],
                            "gap": [r["intent"] for r in gap["rows"]],
                            "hypothetical": gap["hypothetical"],
                        }
                    )
                )
                raise SystemExit(0)
            if action == "pause":
                run = world.submit(confirmed, action=simulate, placement=worker, request_id=key)
            elif action == "recover":
                earlier = world.lookup(key)
                run = earlier.resume()
                assert run.receipt == earlier.receipt
            else:
                long = world.submit(maker, request_id=key)
                assert long.receipt == world.submit(short.window(60), request_id=key).receipt
                run = world.submit(confirmed)
                assert (
                    long.summary()["width_ticks"] == 13
                    and world.submit(short).summary()["width_ticks"] == 12
                )
            print(
                json.dumps(
                    dict(
                        key=run.request_id,
                        run=run.run,
                        graph=run.receipt["graph"],
                        result=run.result(),
                    )
                )
            )
