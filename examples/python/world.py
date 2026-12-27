"""Evaluate a local recording by name. Pass the project directory as the sole argument."""

from pathlib import Path
import sys

from qmtl import Quotes, Session


def first(project: Path):
    maker = Quotes("X", minimum=5, maximum=12, ceiling=2, lots=1)
    with Session.local(project) as session:
        world = session.world("paper")
        run = world.submit(maker, data="day1")
        return run.wait().summary()


if __name__ == "__main__":
    print(first(Path(sys.argv[1])))
