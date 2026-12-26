"""Collect and independently reconstruct the fixed FULL recording comparison."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import gzip
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from qmtl_runtime.dispatch import Authority, evidence_for
from qmtl_runtime.transport import encode
from . import action_report, study_cost
from .dispatch_cases import case
from .latency_io import digest
from .latency_metrics import distribution

INPUT, EXPECTED = case("recording_continuation")
SPEC = INPUT["paired"]
BUILDS = ("base", "candidate")
VERSIONS = (
    "platform",
    "python",
    "ghc",
    "cabal",
    "compiler_abi",
    "clock",
    "columns",
    "stamps",
    "budgets",
)
BEFORE = "75c377d17b898d6634ac5a919e39c936ee3d5701"
ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def worker(checkout: Path, probe: str):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=checkout, text=True).strip()

    revision = git("rev-parse", "HEAD")
    if git("status", "--porcelain"):
        raise ValueError("measure a clean checkout")
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(map(str, (checkout, checkout / "python"))),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONNOUSERSITE="1",
    )
    env.pop("QMTL_KERNEL", None)

    def run(command):
        child.stdin.write(command + "\n")
        child.stdin.flush()
        response = json.loads(child.stdout.readline())
        if "timing" in response and response["timing"]["revision"] != revision:
            raise ValueError("worker revision changed")
        return response

    with subprocess.Popen(
        [sys.executable, "-u", str(ROOT / "scripts" / probe)],
        cwd=checkout,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            yield run
        finally:
            child.stdin.close()
        if child.wait() or git("status", "--porcelain") or revision != git("rev-parse", "HEAD"):
            raise ValueError("worker or source changed")


def capture(base: Path, probe: str):
    with worker(base.resolve(), probe) as old, worker(ROOT, probe) as new:
        workers = dict(base=old, candidate=new)
        volumes = {name: run("volume") for name, run in workers.items()}
        blocks = []
        for i in range(SPEC["cycles"]):
            for name in SPEC["order"]:
                blocks.append(dict(build=name, **workers[name]("time")))
            print(i + 1, len(blocks), flush=True)
        return dict(volumes=volumes, blocks=blocks)


def exchange(request, frames):
    tx = len(encode(dict(op="accountReplay", **request))) + 1
    rx = len(encode(dict(ok=True, value=frames))) + 1
    return tx, rx


def expected_bytes(build, case):
    """Reconstruct the two private ASCII encodings, including each LF."""
    events, frames, readings = [], [], []
    calls = sent = received = 0
    for (key, event), frame in zip(case["events"], case["frames"], strict=True):
        fact = evidence_for(event, Authority.SENDER)
        if build == "base":
            transfers = [
                exchange(dict(config=case["config"], events=events), frames),
                exchange(dict(config=case["config"], events=events + [fact]), frames + [frame]),
            ]
        else:
            transfers = [exchange(dict(after=len(events), event=fact), [frame])]
        for tx, rx in transfers:
            calls += 1
            sent += tx
            received += rx
        readings.append([key, calls, sent, received])
        events.append(fact)
        frames.append(frame)
    return readings


def volume(build, cases, observed):
    readings = {name: expected_bytes(build, cases[name]) for name in SPEC["paths"]}
    if encode(readings) != encode(observed):
        raise ValueError("wire counters and encoded exchanges disagree")
    calls, sent, received = [sum(rows[-1][i] for rows in readings.values()) for i in (1, 2, 3)]
    return dict(
        calls=calls,
        sent=sent,
        received=received,
        total=sent + received,
        events=sum(map(len, readings.values())),
    )


def times(samples):
    events, episodes, verified = [], [], []
    for _, _, begin, prepared, stamps, finish, _ in samples:
        for before, commit, _, last in stamps:
            events.append((last if last is not None else commit) - before)
        episodes.append((stamps[-1][3] or stamps[-1][1]) - prepared)
        verified.append(finish - begin)
    return dict(
        event_ns=distribution(events),
        drain_ns=distribution(episodes),
        verified_ns=distribution(verified),
        elapsed_ns=sum(episodes),
    )


def totals(meta, samples):
    reports = action_report.report(dict(meta, samples=samples, runs=2 * SPEC["cycles"]))
    required = {sink: r["populations"]["required"] for sink, r in reports.items()}
    commands = sum(r["commands"] for r in reports.values())
    if (
        dict(
            episodes_per_build=len(samples),
            commands_per_build=commands,
            required_per_build=sum(r["denominator"] for r in required.values()),
        )
        != EXPECTED["paired"]
    ):
        raise ValueError("incomplete action populations")
    emitted = sum(sum(meta["cases"][name]["bytes"].values()) for name, *_ in samples)
    return dict(
        **times(samples),
        required=required,
        commands=commands,
        emitted=emitted,
        per_sink={s: times([row for row in samples if row[1] == s]) for s in required},
    )


def validate(raw):
    order = SPEC["order"] * SPEC["cycles"]
    if [b["build"] for b in raw["blocks"]] != order or set(raw["volumes"]) != set(BUILDS):
        raise ValueError("unexpected comparison order")
    for block in raw["blocks"]:
        if len(block["load"]) != 3 or not all(math.isfinite(x) and x >= 0 for x in block["load"]):
            raise ValueError("missing host load")


def recording(raw):
    cells = [[p, s] for p in SPEC["paths"] for s in SPEC["sinks"]]
    first = raw["blocks"][0]["timing"]
    sources, samples, cycles = {}, {name: [] for name in BUILDS}, []
    last = 0
    for i, block in enumerate(raw["blocks"]):
        name, meta = block["build"], block["timing"]
        batch = meta["samples"]
        if meta["runs"] != 1 or [row[:2] for row in batch] != cells or batch[0][2] < last:
            raise ValueError("unexpected sample order")
        last = batch[-1][-2]
        identity = {key: meta[key] for key in ("revision", "kernel", "artifact")}
        if identity != sources.setdefault(name, identity) or any(meta[k] != first[k] for k in VERSIONS):
            raise ValueError("build or environment changed")
        for path in SPEC["paths"]:
            if encode(meta["cases"][path]) != encode(first["cases"][path]):
                raise ValueError(f"different decisions at block {i}/{path}")
        samples[name].extend(batch)
        if (i + 1) % len(SPEC["order"]) == 0:
            cycles.append({k: times(rows[-2 * len(cells) :]) for k, rows in samples.items()})
    if sources["base"]["revision"] != BEFORE or sources["candidate"]["revision"] == BEFORE:
        raise ValueError("unexpected baseline")
    result = {}
    for name in BUILDS:
        counts = volume(name, first["cases"], raw["volumes"][name])
        result[name] = dict(**sources[name], pipe=counts, **totals(first, samples[name]))
    return dict(environment={k: first[k] for k in VERSIONS}, cycles=cycles, **result)


def compare(raw):
    for group in ("recording", "study"):
        validate(raw[group])
    result = recording(raw["recording"])
    study = study_cost.compare(raw["study"], {k: result[k]["artifact"] for k in BUILDS}, SPEC["order"])
    return {**result, "study": study}


def verify(folder: Path):
    data = (folder / "raw.json.gz").read_bytes()
    result = dict(raw_sha256=digest(data), **compare(json.loads(gzip.decompress(data))))
    if result != json.loads((folder / "observed.json").read_text()):
        raise ValueError("summary mismatch")
    return result


def main():
    if not __debug__:
        raise SystemExit("checks require assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--base", type=Path, help="collect against this clean baseline checkout")
    args = parser.parse_args()
    if args.base:
        if args.folder.exists():
            parser.error("choose a new output")
        raw = {name: capture(args.base, name + "_probe.py") for name in ("recording", "study")}
        data = gzip.compress(json.dumps(raw, separators=(",", ":")).encode(), mtime=0)
        result = dict(raw_sha256=digest(data), **compare(raw))
        args.folder.mkdir(parents=True)
        (args.folder / "raw.json.gz").write_bytes(data)
        (args.folder / "observed.json").write_text(json.dumps(result, indent=2) + "\n")
    observed = verify(args.folder)
    for key in BUILDS:
        run = observed[key]
        print(key, run["revision"], run["pipe"], run["event_ns"], run["drain_ns"])
        sdk = observed["study"][key]
        print("SDK", key, sdk["body"], sdk["call_ns"], sdk["drain_ns"])


if __name__ == "__main__":
    main()
