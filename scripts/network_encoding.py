"""Isolated M11 encoding costs. Count temporary trace mappings outside the timer."""

from __future__ import annotations

import argparse
import json
import sys
import tracemalloc
from pathlib import Path
from time import monotonic_ns, thread_time_ns
from unittest.mock import patch

from qmtl_runtime.market_history import Decision, observe
from qmtl_runtime.market_store import _row
from qmtl_runtime.market_stream import Pick

from .latency_io import digest
from .market_report import require
from .network_baseline import OUTPUT
from .network_options import direct_row
from .network_probe import ADOPTION, capture_meta, finish
from .network_recovery import PLAN, pick

N = 10000
METHODS = {"off": _row, "direct": direct_row}


def corpus():
    selection = pick()
    return selection, observe(PLAN, selection, 1, lambda: 103)


def counters(fn, pair):
    sizes = []

    def counted(wire):
        def measure(item):
            named = wire(item)
            sizes.append(sys.getsizeof(named))
            return named

        return measure

    with (
        patch.object(Pick, "wire", counted(Pick.wire)),
        patch.object(Decision, "wire", counted(Decision.wire)),
    ):
        records = [fn(item) for item in pair]
    require(records == [_row(event) for event in pair], "changed storage bytes")
    payload = b"".join(body for _, _, body in records)
    return dict(
        mappings=len(sizes),
        shallow_bytes=sum(sizes),
        stored_bytes=len(payload),
        sha256=digest(payload),
    )


def encode_pairs(fn, pair):
    selection, decision = pair
    for _ in range(N):
        fn(selection)
        fn(decision)


def measure(fn, pair):
    begin = monotonic_ns()
    cpu = thread_time_ns()
    encode_pairs(fn, pair)
    elapsed = thread_time_ns() - cpu
    wall = monotonic_ns() - begin
    return dict(cpu_ns=elapsed, wall_ns=wall)


def peaks(fn, pair):
    tracemalloc.start()
    try:
        encode_pairs(fn, pair)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def capture():
    pair = corpus()
    tests = {name: counters(fn, pair) for name, fn in METHODS.items()}
    for fn in METHODS.values():
        encode_pairs(fn, pair)
    rows = []
    for i in range(6):
        order = list(METHODS)
        if i % 2:
            order.reverse()
        for name in order:
            rows.append(dict(repeat=i, method=name, **measure(METHODS[name], pair)))
    return dict(
        counters=tests,
        pairs=N,
        windows=rows,
        traced_peak_bytes={name: peaks(fn, pair) for name, fn in METHODS.items()},
    )


def verify(result):
    require(result["study"] == digest(ADOPTION.read_bytes()) and result["pairs"] == N, "wrong plan")
    for name, fn in METHODS.items():
        actual = counters(fn, corpus())
        recorded = result["counters"][name]
        # Shallow allocation size and peak belong to the recorded interpreter.
        for key in ("sha256", "stored_bytes", "mappings"):
            require(actual[key] == recorded[key], "different encoder")
        require(result["traced_peak_bytes"][name] > 0, "missing footprint")
    schedule = (
        (i, method) for i in range(6) for method in (reversed(METHODS) if i % 2 else METHODS)
    )
    for row, (i, method) in zip(result["windows"], schedule, strict=True):
        require(
            row["repeat"] == i
            and row["method"] == method
            and min(row["cpu_ns"], row["wall_ns"]) > 0,
            "missing encoder times",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.out:
        meta = capture_meta(ADOPTION, args.out)
        data = capture()
        result = dict(**finish(meta), **data)
        verify(result)
        with args.out.open("x") as target:
            json.dump(result, target, sort_keys=True, indent=2)
            target.write("\n")
    else:
        result = json.loads((OUTPUT.parent / "encoding.json").read_bytes())
        verify(result)
    print(result["counters"])


if __name__ == "__main__":
    main()
