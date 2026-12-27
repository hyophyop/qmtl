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


def recovery(world, action, argument):
    if action == "stage":
        plans = [world.explain(MAKER, data="day1", request_id=key) for key in json.loads(argument)]
        print(json.dumps([p.details["binding"]["data"] for p in plans]), flush=True)
        assert input() == "submit"
        for plan in plans:
            try:
                plan.submit()
            except Failure as error:
                assert error.code == "recheck_required"
            else:
                raise AssertionError("Accepted a stale plan")
        return list(world.requests())
    if action == "other":
        key, options = json.loads(argument)
        maker = MAKER.window(options.pop("window")) if "window" in options else MAKER
        return world.submit(maker, request_id=key, **options).summary()
    try:
        if action == "worker":
            world.submit(MAKER, data="day1", placement=worker, request_id=argument)
        else:
            assert action == "timeout"
            world.lookup(argument).wait(timeout=0)
    except Failure as error:
        return [error.code, error.context.get("run")] if action == "timeout" else [error.code]
    raise AssertionError(action)


def check_sync(path, action, key):
    with Session.connect(path) as session:
        world = session.world("paper")
        if action in ("stage", "other", "worker", "timeout"):
            return recovery(world, action, key)
        if action in ("lose", "lose_evaluation"):
            options = dict(action=simulate, placement=worker) if action == "lose" else {}
            req = world.request(
                MAKER,
                data="day1",
                **options,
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
