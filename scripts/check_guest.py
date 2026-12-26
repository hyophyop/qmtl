"""Run the distributed SDK drills on Docker Desktop's Linux host via private TLS."""

from __future__ import annotations
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from .build_research_wheel import build, ROOT, VERSION


def main():
    image = "qmtl-guest:trial-" + secrets.token_hex(10)
    rust = ROOT / "rust/qmtl-sdk"
    with TemporaryDirectory(prefix="qmtl-guest-build.", dir="/tmp") as directory:
        scratch = Path(directory)
        context = scratch / "clients"
        env = {**os.environ, "CARGO_TARGET_DIR": str(rust / "target"), "UV_LINK_MODE": "copy"}

        def execute(*args, cwd=ROOT):
            subprocess.run(args, env=env, cwd=cwd, check=True)

        execute("cabal", "build", "exe:qmtl-kernel")
        host = build(scratch)
        execute("uv", "venv", "--python", sys.executable, scratch / "host")
        tools = scratch / "host/bin"
        execute("uv", "pip", "install", "--python", tools / "python", "--no-index", host)
        execute("cargo", "package", "--locked", "--allow-dirty", "--no-verify", cwd=rust)
        build(context, client_only=True)
        shutil.copyfile(ROOT / "scripts/guest.Dockerfile", context / "Dockerfile")
        shutil.copy(rust / "target/package" / f"qmtl-sdk-{VERSION}.crate", context)
        execute("docker", "build", "-t", image, context)
        try:
            execute(sys.executable, "-m", "scripts.guest_trial", image, tools)
            # Access the same installed kernel as the SDK rehearsals.
            env.pop("PYTHONPATH", None)
            execute(tools / "python", "-m", "scripts.host_loss", "--image", image)
        finally:
            execute("docker", "image", "rm", image)


if __name__ == "__main__":
    main()
