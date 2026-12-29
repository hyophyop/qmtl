"""Time two local checks on identical decoded prefixes including the result log."""

import argparse
import json
import platform
import runpy
import tempfile
from pathlib import Path
from time import perf_counter_ns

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
    order = tuple(variants)
    with tempfile.TemporaryFile() as log:
        for reverse in (False, True):
            for case in want["retain"]:
                item = observations[case]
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
    args = parser.parse_args()
    for result in probe(args.prior, args.pairs):
        print(json.dumps(result))
