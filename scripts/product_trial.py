"""Local product review. Build archives once, then recheck from saved observations.

The main driver owns a temporary package installation. No credentials or
endpoint profiles enter the archive. Only the declared JSON stages are read.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from . import campaign_trial, product_flow, time_first_run
from .campaign_trial import checksum
from .product_evidence import summarize
from .sdk_conformance import Installed, ROOT, RUST, emit


def save(path: Path, data):
    with path.open("x") as out:
        json.dump(data, out, sort_keys=True, indent=2)
        out.write("\n")


def freeze(install: Installed, packages: Path | None):
    """Identify and optionally retain this installation before the first experiment."""
    kernel, frozen = campaign_trial.version(install)
    assert not frozen["modified"]
    if packages:
        packages.mkdir(parents=True, mode=0o700)
        (wheel,) = (install.root / "artifacts").glob("*.whl")
        crate = RUST / "target/package/qmtl-sdk-0.1.0.crate"
        for item in (
            wheel,
            crate,
            install.tools / "qmtl-strategies",
            install.root / "strategies.py",
        ):
            shutil.copy(item, packages / item.name)
            assert checksum(packages / item.name) == frozen["sha256"][item.name]
        save(packages / "version.json", frozen)
    return kernel, frozen


def acquire(install: Installed, directory: Path, initial: tuple[Path, dict]):
    """Use the same files and installed executables as the conformance suite."""
    kernel, frozen = initial
    assert campaign_trial.version(install) == initial
    for name in ("qmtl", "qmtl-rs"):
        with TemporaryDirectory(dir="/tmp", prefix="qmtl-first.") as new:
            (wheel,) = (install.root / "artifacts").glob("*.whl")
            assert checksum(wheel) == frozen["sha256"][wheel.name]
            time_first_run.trial(name, Path(new), wheel)
    emit(stage="rehearsal_begin")
    flow = product_flow.exercise(install)
    assert flow["artifact"] == frozen["artifact"]
    campaign_trial.capture(install, directory / "campaign")
    assert campaign_trial.version(install) == (kernel, frozen)
    save(directory / "exercise.json", dict(version=frozen, flow=flow))


def verify(directory: Path):
    archive = directory / "raw.json.gz"
    raw = json.loads(gzip.decompress(archive.read_bytes()))
    campaign_trial.verify(directory / "campaign")
    campaign = json.loads((directory / "campaign/observed.json").read_bytes())
    expected = summarize(raw, campaign)
    assert {**expected, "raw_sha256": checksum(archive)} == json.loads(
        (directory / "observed.json").read_bytes()
    )
    emit(
        stage="product_verified",
        commit=expected["version"]["commit"],
        build=expected["version"]["artifact"],
        pairs=len(expected["pairs"]),
        late_account=expected["orders"]["late"],
        trade=False,
    )


def measure(path: Path, packages: Path | None):
    events = []
    cmd = ["bash", "scripts/check_install.sh", "--product-raw", str(path)]
    if packages:
        cmd.extend(["--retain-packages", str(packages.resolve())])
    with subprocess.Popen(
        cmd,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            if line.startswith("{"):
                item = json.loads(line)
                if "stage" in item:
                    events.append(item)
        code = process.wait()
        if code:
            raise subprocess.CalledProcessError(code, process.args)
    return events


def capture(directory: Path, packages: Path | None = None):
    directory.mkdir(parents=True, mode=0o700)
    with TemporaryDirectory(dir="/tmp", prefix="qmtl-review.") as local:
        scratch = Path(local)
        events = measure(scratch, packages)
        cut = events.index(dict(stage="passed"))
        assert (
            events[cut + 3] == dict(stage="rehearsal_begin")
            and events[-1]["stage"] == "campaign-verified"
        )
        campaign = json.loads((scratch / "campaign/observed.json").read_bytes())
        launch = json.loads((scratch / "exercise.json").read_bytes())
        raw = dict(
            format=1,
            **launch,
            matrix=events[: cut + 1],
            first=events[cut + 1 : cut + 3],
            campaign_sha256=campaign["raw_sha256"],
        )
        copy = directory / "campaign"
        copy.mkdir()
        for name in ("raw.json.gz", "observed.json"):
            (copy / name).write_bytes((scratch / "campaign" / name).read_bytes())
        archive = directory / "raw.json.gz"
        archive.write_bytes(
            gzip.compress(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode(), mtime=0)
        )
        # Preserve the original observations even if the independent check rejects them.
        report = summarize(raw, campaign)
        save(directory / "observed.json", {**report, "raw_sha256": checksum(archive)})
    verify(directory)


def main():
    if not __debug__:
        raise RuntimeError("Verification requires enabled assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--retain-packages",
        type=Path,
        help="New private folder outside the repository for the exact host wheel and crate",
    )
    args = parser.parse_args()
    if args.action == "capture":
        if args.retain_packages and (
            args.retain_packages.exists() or args.retain_packages.resolve().is_relative_to(ROOT)
        ):
            parser.error("Use a new package folder outside the repository.")
        capture(args.directory.resolve(), args.retain_packages)
    else:
        if args.retain_packages:
            parser.error("Verification only needs the saved evidence.")
        verify(args.directory.resolve())


if __name__ == "__main__":
    main()
