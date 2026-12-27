"""Look up two existing requests and compare the observations available now."""

import asyncio
import json
import sys

from qmtl import AsyncSession, Failure, Session


def compare(profile, left, right):
    with Session.connect(profile) as session:
        world = session.world("paper")
        return world.lookup(left).compare(world.lookup(right))


async def compare_async(profile, left, right):
    async with await AsyncSession.connect(profile) as session:
        world = session.world("paper")
        a = await world.lookup(left)
        b = await world.lookup(right)
        return await a.compare(b)


if __name__ == "__main__":
    mode, *args = sys.argv[1:]
    try:
        answer = asyncio.run(compare_async(*args)) if mode == "async" else compare(*args)
    except Failure as error:
        answer = {"error": error.code}
    print(json.dumps(answer))
