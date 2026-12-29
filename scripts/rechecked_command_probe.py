"""Time two local checks on identical decoded prefixes including the result log."""

import argparse
import json
import platform
import runpy
import tempfile
from pathlib import Path
from time import perf_counter_ns

from qmtl import run_progress
from qmtl.rechecked_commands import retained
from qmtl_runtime.transport import encode

from .rechecked_command_cases import observation
from .trace_comparison_probe import describe


def probe(prior, pairs):
    spec = json.loads(Path("contracts/fixtures/rechecked_commands.json").read_bytes())
    data, want = spec["input"], spec["expected"]
    rows = [{"command": None} for _ in range(10)]
    for i, cmd in zip((2, 4, 8), data["orders"], strict=True):
        rows[i - 1]["command"] = cmd
    source = dict(proof="p7", decision={}, rows=rows)
    old = runpy.run_path(prior)["retained"]
    variants = {"first": old, "final": retained}
    observations = {case: observation(source, data, case) for case in data["cases"]}
    for case, item in observations.items():
        assert old(item) is retained(item) is (case in want["retain"])
    yield from paired(variants, {case: observations[case] for case in want["retain"]}, pairs)


def reviews(prior, pairs):
    data = json.loads(Path("contracts/fixtures/run_progress.json").read_bytes())["input"]
    before = runpy.run_path(prior, run_name="qmtl.prior")
    current = vars(run_progress)
    variants = {"first": before, "final": current}
    cases = {}
    for name in ("candidate", "record_permitted", "replay_failed", "record_failed", "stop_sent"):
        _, state, stage, done, allowed, decision, _ = data["cases"][name]
        progress = dict(
            state=state, stage=stage, complete=done, allowed=allowed, orders=[],
            decision=dict(zip(data["decision_columns"], decision, strict=True)),
            next=data["guidance"].get(name),
        )
        counts = dict(commands=0, rows=0, hypothetical=0, next=progress["next"])
        cases[name] = (progress, counts)

    def reader(module):
        consistent, matches = module["consistent"], module["evidence_matches"]

        def check(item):
            progress, counts = item
            return consistent("campaign", progress) and matches("campaign", progress, counts)

        return check

    yield from paired({k: reader(v) for k, v in variants.items()}, cases, pairs)


def paired(variants, observations, pairs):
    order = tuple(variants)
    with tempfile.TemporaryFile() as log:
        for reverse in (False, True):
            for case, item in observations.items():
                times = {name: [] for name in variants}
                for n in range(-16, pairs):
                    for name in order[::-1] if (n % 2) ^ reverse else order:
                        check = variants[name]
                        start = perf_counter_ns()
                        ok = check(item)
                        log.write(encode([n, case, ok]) + b"\n")
                        log.flush()
                        elapsed = perf_counter_ns() - start
                        assert ok
                        if n >= 0:
                            times[name].append(elapsed)
                yield dict(
                    case=case,
                    reverse=reverse,
                    pairs=pairs,
                    http_bytes=0,
                    input_bytes=len(encode(item)),
                    cpu=platform.machine(),
                    python=platform.python_version(),
                    **{key: describe(samples) for key, samples in times.items()},
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prior", required=True, type=Path)
    parser.add_argument("--pairs", type=int, default=4096)
    parser.add_argument("--reviews", action="store_true", help="Compare run_progress readers")
    args = parser.parse_args()
    measure = reviews if args.reviews else probe
    for result in measure(args.prior, args.pairs):
        print(json.dumps(result))
