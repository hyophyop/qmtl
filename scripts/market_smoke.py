"""Opt-in installed-wheel check. Opens two public connections and no order route."""

import argparse
import json
import subprocess
import tempfile
import time

from qmtl import Binance, Session

NAME = "BTCUSDT"
REQUEST = "public-wheel"


def check(client: Session):
    registration = client.register_market(
        Binance.book_ticker(NAME, connections=2).latest(1_000_000, 1), request_id=REQUEST
    )
    assert registration["progress"]["active"] == 0
    client.resume(REQUEST)
    try:
        deadline = time.monotonic() + 15
        while True:
            status = client.lookup(REQUEST)["progress"]
            if status["active"] == 2 and status["symbols"][NAME]["decision_count"] >= 4:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(status["groups"])
            time.sleep(0.1)
        first = client.market_history(REQUEST, symbol=NAME, limit=2)["progress"]["trace"]["page"]
        assert first["next"] is not None and not status["new_exposure_allowed"]
    finally:
        stopped = client.unsubscribe(REQUEST)["progress"]
    assert stopped["active"] == 0 and stopped["complete"]
    return first, status["groups"][0]["counters"], stopped["symbols"][NAME]["decision_count"]


def collect(client, first):
    page = first
    rows = list(page["rows"])
    while page["next"]:
        page = client.market_history(REQUEST, symbol=NAME, limit=64, cursor=page["next"])[
            "progress"
        ]["trace"]["page"]
        assert page["digest"] == first["digest"]
        rows.extend(page["rows"])
    assert [r["ordinal"] for r in rows] == list(range(1, first["through"] + 1))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rust", help="Also reopen the project with the installed qmtl-market example"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as project:
        with Session.local(project) as client:
            first, counters, total = check(client)
        with Session.local(project) as client:
            assert client.resume(REQUEST)["progress"]["complete"]
            rows = collect(client, first)
            applied = [r["value"] for r in rows if r["kind"] == "apply"]
            assert len(applied) == len({r["update"] for r in applied}) <= total
            # Re-read through the final position separately from the fixed earlier cut.
            if args.rust:
                last = client.market_history(REQUEST, symbol=NAME, limit=256)["progress"]["trace"][
                    "page"
                ]
                complete = collect(client, last)

        if args.rust:
            response = subprocess.check_output(
                [args.rust, "local", project, "history", REQUEST, NAME], timeout=60
            )
            assert json.loads(response) == dict(
                rows=complete, digest=last["digest"], through=last["through"]
            )
        print(
            json.dumps(
                dict(
                    active=2,
                    counters=counters,
                    pinned_rows=len(rows),
                    applied_at_cut=len(applied),
                    applied_at_stop=total,
                    reopened=0,
                    matching_rust_rows=len(complete) if args.rust else None,
                )
            )
        )


if __name__ == "__main__":
    main()
