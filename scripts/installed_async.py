"""Black-box lifetime of a Python caller inside a running event loop."""

import asyncio
import gc
import json
from pathlib import Path
import sys

from qmtl import AsyncSession


async def changed(path: Path, present: bool):
    while path.exists() != present:
        await asyncio.sleep(0.01)


async def exercise(root: Path):
    root = root.resolve()
    socket = root.with_suffix(".sock")
    assert not root.exists() and not socket.exists()
    start = asyncio.create_task(AsyncSession.local(root, control=socket))
    async with asyncio.timeout(60):
        while not (root / "identity.json").exists():
            if start.done():
                await start
                raise AssertionError("the owner never created a project identity")
            await asyncio.sleep(0.01)
    assert socket.exists() and start.cancel()
    await asyncio.sleep(0)
    assert start.cancel()
    try:
        await start
    except asyncio.CancelledError:
        assert not socket.exists()
    else:
        raise AssertionError("A cancelled owner was returned")

    opened = await AsyncSession.local(root, control=socket)
    first = await opened.ready()
    assert socket.exists() and first["trading"] is False
    del opened
    gc.collect()
    await asyncio.wait_for(changed(socket, False), 60)

    async with await AsyncSession.local(root, control=socket) as again:
        now = await again.ready()
        assert now["project"] == first["project"] and now["artifact"] == first["artifact"]
        assert not now["trading"]
    assert not socket.exists()
    return dict(cancellations=2, implicit=True, reopened=True, artifact=first["artifact"], trade=False)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(exercise(Path(sys.argv[1])))))
