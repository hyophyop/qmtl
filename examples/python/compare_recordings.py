"""Read one request's summary or compare two requests at the current observation."""

import asyncio
import json
import sys

from qmtl import AsyncSession, Failure, Session


def compare(profile, left, right=None):
    with Session.connect(profile) as session:
        world = session.world("paper")
        a = world.lookup(left)
        return a.summary() if right is None else a.compare(world.lookup(right))


async def compare_async(profile, left, right=None):
    async with await AsyncSession.connect(profile) as session:
        world = session.world("paper")
        a = await world.lookup(left)
        if right is None:
            return a.summary()
        return await a.compare(await world.lookup(right))


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    try:
        answer = asyncio.run(compare_async(*args)) if mode == "async" else compare(*args)
    except Failure as error:
        answer = {"error": error.code}
    print(json.dumps(answer))
