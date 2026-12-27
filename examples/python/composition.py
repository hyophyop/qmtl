"""Build without a session, exchange with Rust, then inspect one recording."""

from __future__ import annotations

from qmtl import Quotes, bid, full, inventory, lots, minutes, on, quote, state, ticks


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
    return maker, maker30, confirmed


if __name__ == "__main__":
    import json
    from pathlib import Path
    from sys import argv

    from qmtl import Session, read_strategy, simulate, worker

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
