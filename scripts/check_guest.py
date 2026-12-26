"""Run distributed SDK drills on Docker Desktop's Linux host via private TLS."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from . import forecast_checks
from .build_research_wheel import build, ROOT, VERSION
from .campaign_trial import checksum, SDKS
from .product_evidence import one


def validate(record, version):
    """Verify the remote client's observed histories separately from the witness."""
    hashes = record["sha256"]
    assert record["version"] == version and not version["modified"]
    for name in ("qmtl_research-", "qmtl-sdk-"):
        (key,) = [k for k in hashes if k.startswith(name)]
        assert hashes[key] == version["sha256"][key]
    (portable,) = [k for k in hashes if k.startswith("qmtl_client-")]
    assert len(hashes[portable]) == 64
    rows = record["stages"]
    assert Counter(r["stage"] for r in rows) == dict(
        environment=1, two_submissions=2, remote=2, recovery=2, guest_passed=1
    )
    assert rows[-1] == dict(stage="guest_passed")
    env = one(rows, "environment")
    assert env["guest"][0] == "Linux"
    for sdk in SDKS:
        first = one(rows, "two_submissions", sdk=sdk)
        assert (
            first["mode"] == "distributed" and first["last_applied"] == 20 and first["averages"] == 18
        )
        remote = one(rows, "remote", sdk=sdk)
        assert remote["verified_tls"] and remote["study_reconnected"] and remote["applied"] == 20
        assert remote["retained"] == 5 and remote["reconnect_ms"] > 0
        assert remote["artifact"] == version["artifact"]
        forecast_checks.verify(
            dict(artifact=remote["artifact"], restart=True, **remote["study"]), remote["artifact"]
        )
        recovery = one(rows, "recovery", sdk=sdk)
        assert recovery["after"] == 20 and recovery["subscriptions"] == 1 and recovery["transport_loss"]
        assert recovery["restarted"] == ["gateway", "dag", "events"]
    loss = record["witness"]
    assert env["host"] == loss["host"] and env["guest"] == loss["sender"] == loss["replacement"]
    assert loss["control"] == "recovery_required" and loss["old_epoch"] == "ownership_lost"
    assert loss["same_request_duplicate"]
    before, after = loss["before_loss"], loss["after_loss"]
    assert before["digest"] == after["digest"] and before["consumed"]
    assert before["epoch"] == 1 and after["epoch"] == 2
    assert after["pending"] == [before["order"]] and after["resends"] == 0
    assert before["reserved"] == after["reserved"] == 10 and after["available"] == 0
    assert after["action"] == "reconcile" and loss["elapsed_ns"] == sorted(loss["elapsed_ns"])


def same_client(host: Path, portable: Path):
    """The guest runs the portable subset. Every Python source also ships on the host."""
    with ZipFile(host) as full, ZipFile(portable) as small:
        for name in small.namelist():
            if name.endswith(".py"):
                assert full.read(name) == small.read(name), name


def run(packages: Path | None, report: Path | None):
    image = "qmtl-guest:trial-" + secrets.token_hex(10)
    rust = ROOT / "rust/qmtl-sdk"
    with TemporaryDirectory(prefix="qmtl-guest-build.", dir="/tmp") as directory:
        scratch = Path(directory)
        context = scratch / "clients"
        env = {**os.environ, "CARGO_TARGET_DIR": str(rust / "target"), "UV_LINK_MODE": "copy"}

        def execute(*args, cwd=ROOT, collect=False):
            output = subprocess.run(
                args,
                env=env,
                cwd=cwd,
                check=True,
                stdout=subprocess.PIPE if collect else None,
                text=True,
            )
            if collect:
                print(output.stdout, end="", flush=True)
                return output.stdout

        if packages:
            version = json.loads((packages / "version.json").read_bytes())
            (host,) = packages.glob("qmtl_research-*.whl")
            source = packages / f"qmtl-sdk-{VERSION}.crate"
            for path in (host, source):
                assert checksum(path) == version["sha256"][path.name]
        else:
            execute("cabal", "build", "exe:qmtl-kernel")
            host = build(scratch)
            execute("cargo", "package", "--locked", "--allow-dirty", "--no-verify", cwd=rust)
            source = rust / "target/package" / f"qmtl-sdk-{VERSION}.crate"
        execute("uv", "venv", "--python", sys.executable, scratch / "host")
        tools = scratch / "host/bin"
        execute("uv", "pip", "install", "--python", tools / "python", "--no-index", host)
        portable = build(context, client_only=True)
        same_client(host, portable)
        shutil.copyfile(ROOT / "scripts/guest.Dockerfile", context / "Dockerfile")
        shutil.copy(source, context)
        execute("docker", "build", "-t", image, context)
        try:
            results = execute(sys.executable, "-m", "scripts.guest_trial", image, tools, collect=True)
            # Access the same installed kernel as the SDK rehearsals.
            env.pop("PYTHONPATH", None)
            witness = execute(
                tools / "python", "-m", "scripts.host_loss", "--image", image, collect=True
            )
        finally:
            execute("docker", "image", "rm", image)
        if packages:
            record = dict(
                version=version,
                sha256={p.name: checksum(p) for p in (host, source, portable)},
                stages=[json.loads(row) for row in results.splitlines() if row.strip()],
                witness=json.loads(witness),
            )
            validate(record, version)
            if report:
                with report.open("x") as output:
                    json.dump(record, output, sort_keys=True, indent=2)
                    output.write("\n")


def main():
    if not __debug__:
        raise RuntimeError("Verification requires enabled assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", type=Path, help="Private archive folder from product_trial")
    parser.add_argument("--report", type=Path, help="New output file for guest observations")
    args = parser.parse_args()
    if args.report and (args.report.exists() or not args.packages):
        parser.error("Choose a new output and provide the original packages.")
    run(args.packages, args.report)


if __name__ == "__main__":
    main()
