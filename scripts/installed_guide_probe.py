"""Compare two installed guides. The timed interval starts after the build and installation."""

import argparse
import json
import os
import tempfile
from pathlib import Path

from .authoring_guide_checks import run_example
from .sdk_conformance import Installed


def alternating(pair: int, items: tuple):
    return items if pair % 2 else reversed(items)


def measure(package: Path, pair: int, variant: str):
    root = package.resolve()
    tools = root / "env/bin"
    env = {
        "HOME": os.environ["HOME"],
        "PATH": os.pathsep.join((str(tools), os.environ["PATH"])),
        "PYTHONNOUSERSITE": "1",
    }
    commands = (
        ("python", [tools / "python", "-I", root / "authoring_guide.py"]),
        ("rust", [tools / "qmtl-guide"]),
    )
    row = dict(pair=pair, variant=variant, load=os.getloadavg())
    exports = {}
    with tempfile.TemporaryDirectory() as folder:
        sdk = Installed(Path(folder).resolve(), env, tools)
        for name, command in alternating(pair, commands):
            exports[name], row[name] = run_example(sdk, command, sdk.root / name)
    assert exports["python"] == exports["rust"]
    return row, exports["python"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Measurement requires Python assertions.")
    if args.first.samefile(args.result):
        parser.error("Use a separate installation for each build.")
    variants = (("first", args.first), ("result", args.result))
    expected = None
    for pair in range(1, 7):
        for name, package in alternating(pair, variants):
            row, files = measure(package, pair, name)
            if expected is None:
                expected = files
            assert files == expected
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
