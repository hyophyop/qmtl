"""Compare two Rust binaries against the same six local registration responses."""

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import tempfile
from pathlib import Path
from time import perf_counter_ns

import qmtl
from qmtl_runtime.transport import encode

from .event_output_probe import pairs
from .installed_wait_deadline import peer
from .operation_binding_probe import declarations, payload
from .request_recovery_probe import client
from .sdk_conformance import FIXTURES, RUST, emit


def compiler(binary, out):
    # Use each example's own isolated --target-dir, even for identical executables.
    release = binary.parents[1]
    artifacts = [p for p in release.rglob("lib*") if p.suffix in {".rlib", ".so", ".dylib"}]
    flags = ["rustc", "--edition=2024", "--emit=metadata", "--out-dir", out]
    for lib in sorted({p.parent for p in artifacts}):
        flags += ["-L", f"dependency={lib}"]
    for name in ("qmtl", "serde_json"):
        (path,) = [p for p in artifacts if p.name.startswith(f"lib{name}-") and p.suffix == ".rlib"]
        flags += ["--extern", f"{name}={path}"]
    return flags


def check_macros(binaries, tmp, pairs_per_round):
    docs = (RUST / "src/lib.rs").read_text()
    cases = re.findall(r"^/// ```compile_fail,E0308\n(.*?)^/// ```$", docs, re.S | re.M)
    assert len(cases) == 4
    commands = [compiler(path, tmp) for path in binaries]
    for case in cases:
        code = re.sub(r"^/// ", "", case, flags=re.M)
        for i, args in enumerate(commands):
            trial = subprocess.run(
                [*args, "--crate-name", "changed", "--crate-type", "lib", "-"],
                input=code,
                text=True,
                capture_output=True,
                timeout=30,
            )
            if i == 0:
                assert trial.returncode == 0, trial.stderr
            else:
                assert trial.returncode != 0 and "error[E0308]" in trial.stderr, trial.stderr

    def measure(args):
        def invoke():
            start = perf_counter_ns()
            subprocess.run(
                [*args, "--crate-type", "lib", RUST / "checks/operation_bindings.rs"],
                check=True,
                timeout=30,
                capture_output=True,
            )
            return perf_counter_ns() - start

        return invoke

    version = subprocess.check_output(["rustc", "--version"], text=True).strip()
    for reverse in (False, True):
        before, after = pairs(pairs_per_round, reverse, [measure(c) for c in commands])
        emit(
            part="check",
            pairs=pairs_per_round,
            reverse=reverse,
            system=platform.platform(),
            rustc=version,
            load=os.getloadavg(),
            altered_sources=len(cases),
            before=before,
            after=after,
        )


def prepare(channel):
    case = json.loads((FIXTURES / "operation_bindings.json").read_bytes())
    data, want = case["input"], case["expected"]
    declare = declarations(qmtl, data["programs"])

    def exchange(body):
        return body, dict(ok=True, value=channel.call(body)), 0

    registrations = [exchange(json.loads(body)) for body in payload(declare())]
    bindings = [reply["value"] for _, reply, _ in registrations]
    assert [b["build"] for b in bindings] == want["builds"]
    assert [b["semantic"] for b in bindings] == data["programs"]
    script = [
        exchange(dict(op="health")),
        exchange(dict(op="operations", world="paper")),
        *registrations,
        exchange(dict(op="references", world="paper")),
    ]
    return script, encode(dict(bindings=bindings, results=want["results"]))


def run(path, profile, expected, log):
    def measure():
        start = perf_counter_ns()
        raw = subprocess.check_output([path, profile], timeout=30)
        assert encode(json.loads(raw)) == expected
        log.write(raw)
        log.flush()
        return perf_counter_ns() - start

    return measure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--checked", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=64)
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("expected a positive pair count")
    binaries = [args.before, args.checked]
    hashes = [hashlib.sha256(binary.read_bytes()).hexdigest() for binary in binaries]
    with tempfile.TemporaryDirectory() as tmp:
        check_macros(binaries, tmp, args.pairs)
    with client(args.tools) as session:
        script, expected = prepare(session._target.channel)
    for reverse in (False, True):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as log:
            profile = Path(tmp) / "profile"
            count = 2 * (args.pairs + 12)
            variants = [run(path, profile, expected, log) for path in binaries]
            with peer(profile, script * count) as calls:
                before, after = pairs(args.pairs, reverse, variants)
            one = calls[: len(script)]
            assert calls == one * count
            emit(
                system=platform.platform(),
                load=os.getloadavg(),
                pairs=args.pairs,
                reverse=reverse,
                part="registration",
                binaries=hashes,
                trade=False,
                log_bytes=log.tell() // count,
                requests=[up for up, _, _ in one],
                responses=[down for _, down, _ in one],
                before=before,
                after=after,
            )


if __name__ == "__main__":
    main()
