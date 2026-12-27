"""Plan public Spot reception offline. Run with local PROJECT or connect PROFILE."""

import json
import sys

from qmtl import Binance, Failure, Session


def plans(session: Session) -> dict:
    sources = [
        Binance.book_ticker("BTCUSDT"),
        Binance.book_ticker("BTCUSDT", connections=1),
        Binance.book_ticker("BTCUSDT", connections=4),
        Binance.book_ticker(["BTCUSDT", "ETHUSDT", "SOLUSDT"]),
        Binance.book_ticker(["BTCUSDT", "ETHUSDT", "SOLUSDT"], connections=1),
        Binance.book_ticker(["BTCUSDT", "ETHUSDT", "SOLUSDT"], connections=4, shards=3),
    ]
    plans = [source.latest(ttl_us=1_000_000, minimum_bps=1) for source in sources]
    results = []
    for i, plan in enumerate(plans):
        key = f"market-example-{i}"
        reply = session.register_market(plan, request_id=key)
        receipt = reply["receipt"]
        assert session.lookup(run=receipt["run"])["receipt"] == receipt
        results.append(
            dict(plan=receipt["plan"], graph=receipt["graph"], active=reply["progress"]["active"])
        )
    try:
        session.register_market(plans[2], request_id="market-example-0")
    except Failure as exc:
        if exc.code != "request_conflict":
            raise
    else:
        raise AssertionError("changed topology was accepted under the original ID")
    # A stopped receipt remains closed across resume and process restarts.
    session.unsubscribe("market-example-0")
    page = session.market_history("market-example-0", symbol="BTCUSDT")["progress"]["trace"]["page"]
    assert not page["rows"] and page["next"] is None and page["through"] == 0
    return dict(
        plans=results,
        stopped=session.resume("market-example-0")["progress"]["state"],
        trace=session.trace("market-example-5")["progress"]["trace"]["plan_version"],
    )


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["local", project]:
            owner = Session.local(project)
        case ["connect", profile]:
            owner = Session.connect(profile)
        case _:
            raise SystemExit("Use local PROJECT or connect PROFILE")
    with owner:
        print(json.dumps(plans(owner)))
