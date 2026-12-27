"""Run in isolated mode on a machine with only the Python client wheel."""

import json
import sys
from pathlib import Path

from qmtl import Failure, Session, read_strategy, simulate, worker


def start(world, confirmed):
    run = world.submit(confirmed, data="day1", action=simulate, placement=worker)
    assert run.summary()["stage"] == "accepted"
    return {"request": run.request_id, "reference": str(run.reference())}


def inspect(world, maker, confirmed, saved):
    before = world.requests()
    observed = world.reopen(saved["reference"])
    assert observed.request_id == saved["request"] and observed.summary()["stage"] == "reconciled"
    assert observed.receipt == world.lookup(saved["request"]).receipt
    assert before == world.requests()

    day = world.submit(maker, data="day1").wait()
    gap = world.submit(maker, data="gap").wait()
    expected = world.submit(confirmed, data="day1").wait()
    left, right = expected.result(), observed.result()
    assert left["rows"] == right["rows"] and left["snapshot"] == right["snapshot"]
    assert left["hypothetical"] == right["orders"] and left["orders"] == right["hypothetical"] == []
    assert expected.receipt["graph"] == observed.receipt["graph"]
    assert not left["trading"] and not right["trading"]
    return {
        "day": day.summary(),
        "gap": gap.summary(),
        "baseline": expected.request_id,
        "comparison": expected.compare(observed),
        "decisions": [row["intent"] for row in right["rows"]],
        "commands": len(right["orders"]),
    }


def refusal(path):
    try:
        read_strategy(Path(path).read_bytes())
    except Failure as error:
        return [error.code, error.context["port"]]
    raise AssertionError(path)


def main():
    if sys.argv[1] == "reject":
        return [refusal(path) for path in sys.argv[2:]]
    profile, folder, phase = sys.argv[1:]
    rule = Path(folder)
    confirmed = read_strategy((rule / "confirmed").read_bytes())
    with Session.connect(profile) as session:
        world = session.world("paper")
        if phase == "start":
            return start(world, confirmed)
        assert phase == "inspect"
        maker = read_strategy((rule / "maker").read_bytes())
        return inspect(world, maker, confirmed, json.load(sys.stdin))


if __name__ == "__main__":
    print(json.dumps(main()))
