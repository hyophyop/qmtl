"""ABBA order with a fixed tape and fresh processes. Keep individual samples."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .latency_check import compare
from .latency_inputs import actions
from .latency_io import digest, invoke
from .latency_metrics import distribution
from .latency_run import compressed
from .strategy_cases import DEFINITIONS


def run(old, new, root):
    root.mkdir(exist_ok=False)
    tape = actions()
    spec = tape.spec(DEFINITIONS)
    proofs = set()
    result = []
    for label, exe in [("before", old), ("after", new), ("after", new), ("before", old)]:
        raw = invoke(exe, spec)
        diff = compare(tape, spec, raw)
        if diff:
            raise ValueError(f"{diff.input} {diff.rule}")
        proofs.add(raw.costs["proof_digest"])
        groups = []
        for offset in range(0, len(raw.samples), 500):
            chunk = raw.samples[offset : offset + 500]
            groups.append(
                {
                    "after_decode_ns": distribution(x["end"] - x["decode"] for x in chunk),
                    "from_receipt_ns": distribution(x["end"] - x["receipt"] for x in chunk),
                    "worker_allocated": distribution(x["alloc"] for x in chunk),
                }
            )
        identity = compressed(
            root / f"{len(result)}.json.gz",
            dict(header=raw.header, samples=raw.samples, footer=raw.footer),
        )
        result.append(
            dict(
                build=label,
                kernel=digest(exe.read_bytes()),
                log=raw.costs,
                cpu_ns=raw.footer["after"]["cpu"] - raw.header["before"]["cpu"],
                windows=groups,
                sha256=identity,
            )
        )
        print(
            label,
            [r["after_decode_ns"]["p50"] for r in groups],
            [r["worker_allocated"]["p50"] for r in groups],
            flush=True,
        )
    if len(proofs) != 1:
        raise ValueError("changed output, exclude all cost comparisons")
    (root / "manifest.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("root", type=Path)
    opts = parser.parse_args()
    run(opts.before, opts.after, opts.root)
