"""Time recorded dispatches with the actual process journal and two local sinks."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import platform
import socket
import subprocess
import tempfile
from time import perf_counter_ns as clock

from qmtl_runtime.artifact import artifact
from qmtl_runtime.dispatch import Authority, Journal, command_record
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import encode

from .build_identity import compiler_metadata
from .action_cases import DATA, episode, verify
from .dispatch_cases import reference
from .dispatch_trial import same, read_all
from .latency_io import digest, kernel_path
from .latency_inputs import LOAD


@contextmanager
def boundary(path, mode):
    if mode == "record":
        with path.open("xb", buffering=0) as dest:

            def record(data):
                if dest.write(data) != len(data):
                    raise RuntimeError("partial recording")

            yield record, path.read_bytes
    elif mode == "socket":
        left, right = socket.socketpair()
        with left, right:
            left.settimeout(2)
            right.settimeout(2)

            def received():
                left.shutdown(socket.SHUT_WR)
                return read_all(right)

            yield left.sendall, received
    else:
        raise ValueError(mode)


def prepare(kernel, trial):
    rows = reference(kernel, trial.config, [v for _, v in trial.events])
    check = verify(trial, rows)
    payloads = {
        key: encode(command_record(frame)) for key, frame in check.items() if "command" in frame
    }
    return rows, payloads


def sample(path, trial, sink, expected, authority=Authority.SENDER):
    frames, payloads = expected
    begin = clock()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        with (
            Journal(
                root / "account.db", path, trial.config, create=True, location=authority
            ) as journal,
            boundary(root / "sink", sink) as (write, receive),
        ):
            prepared = clock()
            observed = []
            stamps = []
            for key, fact in trial.events:
                received = clock()
                effect = journal.apply(key, fact)
                recorded = clock()
                if effect.outbound:
                    write(effect.outbound[:1])
                    first = clock()
                    write(effect.outbound[1:])
                    last = clock()
                else:
                    first = last = None
                stamps.append([received, recorded, first, last])
                observed.append(effect.frame)
                if effect.outbound != payloads.get(key) or effect.duplicate:
                    raise RuntimeError({"event": key, "mismatch": "command"})
            same(frames, observed)
            actual = receive()
            if b"".join(payloads.values()) != actual:
                raise ValueError("recorded bytes differ")
            same(frames, journal.read().frames)
            # A duplicate journal key only returns the old proof.
            for key, fact in trial.events:
                if key in payloads:
                    check = journal.apply(key, fact)
                    if not check.duplicate or check.outbound is not None:
                        raise RuntimeError({"duplicate": key})
            finish = clock()
    return [trial.name, sink, begin, prepared, stamps, finish, digest(actual)]


def collect(path, repeats, *, paired=False):
    def read(*command):
        return subprocess.check_output(command, text=True).strip()

    result = dict(
        started=datetime.now(timezone.utc).isoformat(),
        revision=read("git", "rev-parse", "HEAD"),
        artifact=artifact(path),
        kernel=digest(path.read_bytes()),
        **compiler_metadata(path),
        platform=platform.platform(),
        python=platform.python_version(),
        clock="perf_counter_ns",
        runs=repeats,
        columns=["name", "sink", "begin", "prepared", "stamps", "verified", "wire_sha256"],
        stamps=["before_entry", "after_commit", "first_byte", "last_byte"],
        budgets=LOAD["internal_us"],
        cases={},
        samples=[],
    )
    trials = [episode(k) for k in DATA["paths"]]
    proofs = {}
    with Kernel(path) as kernel:
        for trial in trials:
            proofs[trial.name] = prepare(kernel, trial)
            frames, payloads = proofs[trial.name]
            result["cases"][trial.name] = dict(
                config=trial.config,
                events=trial.events,
                frames=frames,
                bytes={k: len(v) for k, v in payloads.items()},
            )
    order = [(t, s) for t in trials for s in DATA["sinks"]]
    if paired:
        result.update(runs=2 * repeats, comparison_cycles=repeats, order=DATA["order"])
        result["columns"].insert(0, "sync")
    for i in range(repeats):
        for trial, sink in order if i % 2 == 0 else reversed(order):
            if paired:
                for label in DATA["order"]:
                    sample_row = sample(path, trial, sink, proofs[trial.name], Authority(label))
                    result["samples"].append([label, *sample_row])
            else:
                result["samples"].append(sample(path, trial, sink, proofs[trial.name]))
        if (i + 1) % 8 == 0:
            print(i + 1, len(result["samples"]), flush=True)
    if result["artifact"] != artifact(path):
        raise ValueError("active artifact changed during timing")
    result["finished"] = datetime.now(timezone.utc).isoformat()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--paired", action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output")
    report = collect(
        kernel_path(),
        DATA["comparison_cycles"] if args.paired else DATA["runs_per_cell"],
        paired=args.paired,
    )
    data = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
    with args.output.open("xb") as target:
        target.write(gzip.compress(data, mtime=0))


if __name__ == "__main__":
    main()
