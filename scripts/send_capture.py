"""Reproduce paired isolated M12 inputs and observations into a fresh directory."""

from __future__ import annotations

import argparse
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from qmtl_runtime.artifact import artifact

from .latency_io import digest, kernel_path, wire
from .market_capture import host, save, version
from .send_loss import DATA
from .send_loss import trial as loss
from .send_trial import PROTOCOL, schedule, trial


def clean():
    if subprocess.check_output(["git", "status", "--porcelain"]):
        raise ValueError("record from a clean revision")
    return version()


def capture(destination: Path):
    revision = clean()
    destination.mkdir(exist_ok=False)
    kernel = kernel_path()
    meta = dict(
        revision=revision,
        host=host(),
        artifact=artifact(kernel),
        protocol=digest(PROTOCOL.read_bytes()),
        started=datetime.now(timezone.utc).isoformat(),
    )
    cases = tuple(schedule())
    meta["schedule"] = digest(wire(list(map(asdict, cases))))
    with TemporaryDirectory() as work:
        meta["crashes"] = [loss(Path(work), kernel, key) for key in DATA["lost_after_consumption"]]
    files = {}
    block = []
    for n, case in enumerate(cases, 1):
        with TemporaryDirectory() as work:
            row = trial(Path(work), kernel, case)
        block.append(row)
        if n == len(cases) or case.levels != cases[n].levels or case.fault != cases[n].fault:
            name = f"{case.repeat}-{case.fault}-{case.levels}.json.gz"
            files[name] = save(destination / name, block)
            print(f"{n}/{len(cases)} {name} {files[name][:12]}", flush=True)
            block = []
    if clean() != revision or artifact(kernel) != meta["artifact"]:
        raise ValueError("revision or kernel changed")
    meta.update(files=files, finished=datetime.now(timezone.utc).isoformat())
    (destination / "manifest.json").write_bytes(wire(meta) + b"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    capture(parser.parse_args().destination)
