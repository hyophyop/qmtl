"""Isolate selector and slot lifecycle cost on the same immutable proposals."""

from __future__ import annotations

import json
import platform
import sys
import tracemalloc
from hashlib import sha256
from time import perf_counter_ns, thread_time_ns

from qmtl_runtime.dispatch_gate import Intent, Lane
from qmtl_runtime.dispatch_pool import End, Link, Pool, Selection

from .dispatch_cases import cancel, request, send

COUNT = 4096


def proposal(event):
    return Intent.request(
        "request", command=event["command"], version=event["version"], cut=event["cut"]
    )


ORDER = request()
NEW = proposal(send(ORDER, deadline=10**8))
CANCEL = proposal(cancel(ORDER, 300, 2, deadline=10**8))


def run(selection, split, n=COUNT):
    lanes = (Lane.NEW, Lane.CANCEL) if split else (Lane.SHARED,) * 2
    pool = getattr(Pool, "open", Pool)(
        1,
        tuple(Link(str(j), lanes[j // 4], 1, online=j not in (0, 4)) for j in range(8)),
        selection,
    )
    trace = bytearray(2 * n)
    remaining = []
    times = []
    cpu_start = thread_time_ns()
    start = perf_counter_ns()
    for i in range(n):
        now = 100 * i
        intent = NEW if i % 4 < 3 else CANCEL
        before = perf_counter_ns()
        pool, choice = pool.prepare(intent, now, now + 100)
        times.append(perf_counter_ns() - before)
        if choice is None:
            raise RuntimeError("unexpected starvation")
        slot = choice.slot
        path = slot.attempt.connection
        trace[2 * i] = int(path)
        trace[2 * i + 1] = int(choice.candidate) if choice.candidate else 255
        remaining.append((slot, now))
        if len(remaining) >= 2:
            done, previous = remaining.pop(0)
            cost = 75 if done.attempt.connection in ("2", "6") else 10
            pool = pool.finish(done, End.COMPLETE, now + cost, started_us=previous)
    for slot, previous in remaining:
        pool = pool.finish(slot, End.COMPLETE, now + 80, started_us=previous)
    wall = perf_counter_ns() - start
    cpu = thread_time_ns() - cpu_start
    if pool.outstanding:
        raise RuntimeError("slot leak")
    times.sort()
    return dict(
        selection=selection.value,
        split=split,
        n=n,
        sha256=sha256(trace).hexdigest(),
        cpu_ns=cpu,
        wall_ns=wall,
        prepare_p50_ns=times[(n - 1) // 2],
        prepare_p99_ns=times[(99 * n - 1) // 100],
    )


def main():
    cases = [(mode, split) for mode in Selection for split in (False, True)]
    for case in cases:
        run(*case, 128)
    rows = []
    for i in range(5):
        for case in cases[i:] + cases[:i]:
            rows.append(run(*case))
    peaks = []
    for case in cases:
        tracemalloc.start()
        run(*case, 128)
        peaks.append(tracemalloc.get_traced_memory()[1])
        tracemalloc.stop()
    print(
        json.dumps(
            dict(
                host=platform.platform(),
                python=platform.python_version(),
                revision=sys.argv[1],
                rows=rows,
                peak_128=peaks,
            )
        )
    )


if __name__ == "__main__":
    main()
