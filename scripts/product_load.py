"""Drive local kernel and account trials with a retained installation.

Only the four fixed Tardis extracts are read. A venue connection is never opened.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .campaign_trial import checksum
from .product_trial import save
from .sdk_conformance import ROOT


def market_evidence(capture):
    origin = json.loads((ROOT / "verification/m7-market.json").read_bytes())
    for name, count in origin["rows"].items():
        file = capture / name
        if len(file.read_bytes().splitlines()) != count or checksum(file) != origin["sha256"][name]:
            raise ValueError(f"Different market capture {name}")
    return origin


def prepare(folder, packages):
    version = json.loads((packages / "version.json").read_bytes())
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    modified = subprocess.check_output(
        ["git", "status", "--porcelain", "--", "scripts", "contracts", "verification/m7-market.json"],
        cwd=ROOT,
    )
    if modified or version["modified"] or version["commit"] != revision:
        raise ValueError("Use a clean checkout of the measured package revision")
    (wheel,) = packages.glob("qmtl_research-*.whl")
    for item in (wheel, packages / "strategies.py", packages / "qmtl-strategies"):
        if checksum(item) != version["sha256"][item.name]:
            raise ValueError(f"Package mismatch {item.name}")
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in (
            "VIRTUAL_ENV",
            "PYTHONPATH",
            "PYTHONHOME",
            "QMTL_KERNEL",
            "QMTL_QUESTDB_JAR",
            "UV_PROJECT_ENVIRONMENT",
        )
    }
    env.update(PYTHONNOUSERSITE="1", UV_LINK_MODE="copy", PYTHONDONTWRITEBYTECODE="1")
    envdir = folder / "env"
    python = envdir / "bin/python"
    subprocess.run(
        ["uv", "venv", "--offline", "--python", sys.executable, envdir],
        cwd=folder,
        env=env,
        check=True,
    )
    subprocess.run(
        ["uv", "pip", "install", "--no-index", "--python", python, wheel],
        cwd=folder,
        env=env,
        check=True,
    )
    (kernel,) = envdir.glob("lib/python*/site-packages/qmtl_runtime/_bin/qmtl-kernel")
    if checksum(kernel) != version["sha256"][kernel.name]:
        raise ValueError("Installed kernel differs from the original build")
    env["QMTL_KERNEL"] = str(kernel)
    return version, env, python, kernel


def measure(directory, packages, capture):
    origin = market_evidence(capture)
    directory.mkdir(parents=True)
    with TemporaryDirectory(prefix="qmtl-load.") as private:
        version, env, python, kernel = prepare(Path(private), packages)

        def run(name, *args, record=None):
            print(name, *args, flush=True)
            result = subprocess.run(
                [python, "-m", "scripts." + name, *args],
                cwd=ROOT,
                env=env,
                stdout=subprocess.PIPE if record else None,
                check=True,
            )
            if record:
                save(directory / record, json.loads(result.stdout))

        save(
            directory / "basis.json",
            dict(version=version, market=origin, load_average=list(os.getloadavg())),
        )
        first, reverse, operations = (directory / name for name in ("first", "reverse", "operation"))
        for root, selection in [
            (first, ["--capture", capture]),
            (reverse, ["--groups", "normal", "placement", "--reverse"]),
            (operations, ["--groups", "operation"]),
        ]:
            run("latency_run", root, "--installed", packages, *selection)
            if root != operations:
                run("placement_trial", root, root / "placement.json")
        run("action_trial", directory / "actions.json.gz")
        run("action_trial", directory / "paired.json.gz", "--paired")
        run("budget_trial", "--run", directory / "capacity")
        run("dispatch_trial", "--kernel", kernel, record="process.json")
        run("confirmation_checks", record="confirmed.json")
        if origin != market_evidence(capture):
            raise ValueError("Changed market capture")
        run("load_evidence", directory, "--seal")


def main():
    if not __debug__:
        raise RuntimeError("Verification requires enabled assertions")
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("directory", type=Path)
    args.add_argument("--packages", type=Path, required=True)
    args.add_argument("--market", type=Path, required=True)
    opts = args.parse_args()
    measure(opts.directory.resolve(), opts.packages.resolve(), opts.market.resolve())


if __name__ == "__main__":
    main()
