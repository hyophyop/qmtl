"""Cumulative clean installation, first mean and first denied request per client.

Assumes the archives from check_install.sh or a host-local wheel in dist and
a packaged SDK under the Cargo target directory. Fully offline after packaging.
"""

import argparse
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import sys

from .sdk_conformance import Installed, RUST, ROOT, check_output, elapsed, emit, launch, now


def trial(sdk: str, root: Path, wheel: Path):
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "PYTHONPATH",
            "PYTHONHOME",
            "VIRTUAL_ENV",
            "UV_PROJECT_ENVIRONMENT",
            "QMTL_KERNEL",
            "QMTL_QUESTDB_JAR",
            "CARGO_TARGET_DIR",
        }
    }
    env["UV_LINK_MODE"] = "copy"
    env["PYTHONNOUSERSITE"] = "1"

    def run(*args):
        subprocess.run(args, env=env, cwd=root, check=True, timeout=360)

    venv = root / "env"
    tools = venv / "bin"
    start = now()
    run("uv", "venv", "--offline", "--python", sys.executable, venv)
    run("uv", "pip", "install", "--no-index", "--python", tools / "python", wheel)
    env["PATH"] = str(tools) + os.pathsep + env["PATH"]
    if sdk == "qmtl-rs":
        run("tar", "-xzf", RUST / "target/package/qmtl-sdk-0.1.0.crate")
        run(
            "cargo",
            "install",
            "--offline",
            "--locked",
            "--debug",
            "--path",
            root / "qmtl-sdk-0.1.0",
            "--root",
            venv,
        )
    installed = elapsed(start)
    with launch(Installed(root, env, tools), sdk, "first") as client:
        ready = client.call("ready")
        first = client.submit("publish")
        assert first["progress"]["contiguous"] == 13
        client.submit("analyze")
        visible = client.until("analyze", lambda p: len(p.get("results", [])) >= 3)
        mean = elapsed(start)
        assert visible["results"][2] == [3, 3, 6]
        denied = client.call("promote", world="research", expect="forbidden")
        diagnosis = elapsed(start)
        assert denied["stage"] == "admit"
        check_output(client.call("wait", request_id="analyze")["progress"])
    emit(
        sdk=sdk,
        stage="installation_clock",
        artifact=ready["artifact"],
        diagnosis=[denied["stage"], denied["error"]],
        installed_ms=installed,
        first_mean_ms=mean,
        first_diagnosis_ms=diagnosis,
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Do not disable checks")
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--dist", type=Path, default=ROOT / "dist")
    options = args.parse_args()
    (wheel,) = options.dist.resolve().glob("qmtl_research-*.whl")
    for name in ("qmtl", "qmtl-rs"):
        with TemporaryDirectory(dir="/tmp", prefix="qmtl-clock.") as scratch:
            trial(name, Path(scratch), wheel)
