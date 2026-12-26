"""Two independent projects inside a caller-owned event loop."""

import asyncio
import json
from pathlib import Path
import sys

from qmtl import AsyncSession, Failure, ObserveThree, PublishDemo, Tags


async def example(root: Path) -> dict:
    loop = asyncio.get_running_loop()
    tags = Tags(["quote", "demo"])
    publish = PublishDemo(tags)
    observe = ObserveThree(tags)
    async with await AsyncSession.local(root / "left") as left:
        a = await left.submit(publish, request_id="publish")
        async with await AsyncSession.local(root / "right") as right:
            b = await right.submit(publish, request_id="publish")
            assert a["receipt"]["project"] != b["receipt"]["project"]
            assert a["progress"]["stream"] != b["progress"]["stream"]
            await left.close()
            assert asyncio.get_running_loop() is loop and not loop.is_closed()
            try:
                await left.ready()
            except Failure as failure:
                assert failure.code == "session_closed"
            else:
                raise AssertionError("closed session answered")
            await right.submit(observe, request_id="analyze")
            async with await AsyncSession.local(root / "left") as reopened:
                assert (await reopened.lookup("publish"))["receipt"] == a["receipt"]
                assert (await reopened.submit(publish, request_id="publish"))["receipt"] == a["receipt"]
                try:
                    await reopened.lookup(run=b["receipt"]["run"])
                except Failure as failure:
                    assert failure.code == "not_found"
                else:
                    raise AssertionError("another project exposed its result")
                result = await right.wait("analyze")
                assert result["progress"]["binding"]["stream"] == b["progress"]["stream"]
    assert asyncio.get_running_loop() is loop and not loop.is_closed()
    return {"publish": b, "analyze": result}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(example(Path(sys.argv[1])))))
