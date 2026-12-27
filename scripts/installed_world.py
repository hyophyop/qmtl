"""Installed SDK probe, separate from the author's first-run example."""

import asyncio
import json
import sys

from qmtl import (
    AsyncSession,
    DataRef,
    Failure,
    Quotes,
    Session,
    campaign,
    simulate,
    worker,
)

MAKER = Quotes("X", 5, 12, 2, 1)


def check_sync(path, action, key):
    with Session.connect(path) as session:
        world = session.world("paper")
        if action == "lose":
            req = world.request(
                MAKER,
                data="day1",
                action=simulate,
                placement=worker,
                request_id=None if key == "auto" else key,
            )
            key = req.request_id
            print(json.dumps({"key": key}), flush=True)
            assert input() == "armed"
            try:
                req.submit()
            except Failure as failure:
                assert failure.code == "outcome_unknown" and failure.context == {"request_id": key}
                return {"lost": key}
            raise AssertionError("The first reply reached the client")
        assert action == "recover" and key in world.requests()
        original = world.lookup(key)
        same = world.submit(
            MAKER, data=DataRef("day1", 7), action=simulate, placement=worker, request_id=key
        )
        assert same.receipt == original.receipt
        assert (
            same.status()["stage"] == same.trace()["stage"] == same.result()["stage"] == "accepted"
        )
        resumed = same.resume().wait()
        stop = resumed.withdraw()
        assert stop.receipt["plan"]["target"] == resumed.run
        return {"receipt": resumed.receipt, "withdraw": stop.summary()}


async def check_async(path, action):
    async with (
        await AsyncSession.local(path) if action == "local" else await AsyncSession.connect(path)
    ) as session:
        world = session.world("paper")
        request = world.request(MAKER)
        plan = await request.explain()
        assert plan.details["binding"]["data"] == "day1@7"
        assert request.request_id not in await world.requests()
        run = await (await plan.submit()).wait()
        gap = await (await world.submit(MAKER, data="gap")).wait()
        review = await (await world.submit(MAKER, data="day1", action=campaign("demo", "B"))).wait()
        assert (await review.status())["state"] == "candidate"
        assert (await world.lookup(run.request_id)).receipt == run.receipt
        assert (await run.trace())["rows"] == (await run.result())["rows"]
        return {"first": run.summary(), "gap": gap.summary(), "graph": run.receipt["graph"]}


if __name__ == "__main__":
    path, action, key = sys.argv[1:]
    result = (
        asyncio.run(check_async(path, action))
        if action in ("local", "connect")
        else check_sync(path, action, key)
    )
    print(json.dumps(result))
