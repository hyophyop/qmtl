"""Docker Desktop guest on a separate Linux kernel. No repository or host state is mounted."""

from __future__ import annotations
from contextlib import contextmanager
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

from .private_ca import issuer
from . import forecast_checks
from .sdk_conformance import (
    Client,
    Installed,
    check_output,
    control,
    emit,
    external,
    now,
    elapsed,
    single,
    recover,
)
from .mode_checks import check_trace


@contextmanager
def guest(image: str, sdk: str, profile: Path, path: Path):
    # Only the short-lived research profile is exposed, read-only, to a client.
    args = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--cap-drop=ALL",
        "--read-only",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--security-opt=no-new-privileges",
        "--mount",
        f"type=bind,src={profile.resolve()},dst=/profile.json,readonly",
        image,
        sdk,
        "client",
        "--profile",
        "/profile.json",
    ]
    process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    client = Client(sdk, process, path)
    try:
        yield client
    finally:
        client.stop()


def run(image: str, installed: Installed):
    facts = subprocess.check_output(
        [
            "docker",
            "run",
            "--rm",
            "--read-only",
            "--cap-drop=ALL",
            image,
            "python",
            "-c",
            "import json,shutil,platform; assert shutil.which('qmtl-runtime') is None; print(json.dumps([platform.system(),platform.release(),platform.machine()]))",
        ],
        text=True,
    )
    emit(
        stage="environment",
        host=[platform.system(), platform.release(), platform.machine()],
        guest=json.loads(facts),
    )
    trust = issuer(installed.root / "certificates")
    options = trust.args("host.docker.internal")
    for sdk in ("qmtl", "qmtl-rs"):
        with external(installed, "guest-" + sdk, options=options) as (profile, path):
            status = control(path, "status")
            with guest(image, sdk, profile, path) as client:
                first, second = single(client, "distributed")
                rows = check_trace(client, first["run"], "distributed")
                ready = client.call("ready")
                forecast = forecast_checks.exercise(client, ready)
            assert control(path, "status") == status
            start = now()
            with guest(image, sdk, profile, path) as reconnect:
                assert reconnect.submit("publish")["receipt"] == first
                again = reconnect.submit("analyze")
                assert again["receipt"] == second
                check_output(again["progress"])
                assert check_trace(reconnect, first["run"], "distributed") == rows
                elapsed_reconnect = elapsed(start)
                assert forecast_checks.inspect(reconnect, ready["artifact"]) == forecast["chain"]
            assert control(path, "status") == status
            emit(
                stage="remote",
                sdk=sdk,
                verified_tls=True,
                artifact=ready["artifact"],
                reconnect_ms=elapsed_reconnect,
                study=forecast,
                study_reconnected=True,
                applied=len(rows),
                retained=len(status["children"]),
            )
        with external(installed, "faults-" + sdk, options=options) as (profile, path):
            with guest(image, sdk, profile, path) as client:
                first, second = recover(client, "distributed")
                check_trace(client, first["run"], "distributed")
            retained = control(path, "status")
            with guest(image, sdk, profile, path) as reconnect:
                assert reconnect.call("lookup", run=second["run"])["receipt"] == second
            assert control(path, "status") == retained
    emit(stage="guest_passed")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Do not disable contract assertions")
    with TemporaryDirectory(prefix="qmtl-guest.", dir="/tmp") as td:
        root = Path(td)
        tools = Path(sys.argv[2]).resolve()
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("PYTHONPATH", "QMTL_KERNEL", "QMTL_QUESTDB_JAR", "VIRTUAL_ENV", "PYTHONHOME")
        }
        env["PATH"] = str(tools) + os.pathsep + env["PATH"]
        run(sys.argv[1], Installed(root, env, tools))
