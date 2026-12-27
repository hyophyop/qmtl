"""Alternate two owners on the same synthetic calls and check every committed row.

Use a trusted local qmtl_runtime directory for --before. No HTTP, durable disk,
venue or orders. SQLite transactions and an in-memory authority are included.
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import sqlite3
import statistics
import sys
import tempfile
from contextlib import closing
from importlib import import_module, util
from pathlib import Path
from time import perf_counter_ns as now
from types import SimpleNamespace

from qmtl_runtime.catalog import example
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.paper import Paper
from qmtl_runtime.recording import parse
from qmtl_runtime.transport import encode

from examples.python.operations import handler


def baseline(folder):
    if folder is None:
        return Paper
    module = util.spec_from_file_location("previous_owner", folder / "__init__.py")
    package = util.module_from_spec(module)
    sys.modules[module.name] = package
    module.loader.exec_module(package)
    return import_module("previous_owner.paper").Paper


def request(kernel, count):
    strategy = handler().wire()
    tape = example(gap=False)
    q = tape["events"][0]
    tape["events"] = [
        dict(q, seq=n + 41, ask=8 if n % 5 == 2 else 9, at=[n] * 3) for n in range(count)
    ]
    dag = dict(
        kind="simulate",
        strategy=strategy,
        recording=tape,
        placement="local",
        latency="exploratory",
        artifact="current",
    )
    plan = parse(dag, kernel).plan()
    return dict(
        op="paper",
        operation="run",
        world="paper",
        subject="reader",
        run="R7",
        plan=plan,
        artifact="K1",
        dag=dag,
    )


def execute(owner, kernel, query):
    request_bytes = reply_bytes = inspections = 0

    def compute(*a, **kw):
        nonlocal request_bytes, reply_bytes
        result = kernel.exchange(*a, **kw)
        request_bytes += result.request_bytes
        reply_bytes += result.response_bytes
        return result.value

    authority = dict(current=7, read_version=3, allowed=True, same_owner=True, decision=None)

    def world(request):
        nonlocal inspections
        inspections += 1
        if request["op"] == "commit_paper":
            authority.update(decision=dict(version=7, grant_revision=3, digest=request["digest"]))
        else:
            assert request["op"] == "inspect_paper"
        return dict(authority)

    settings = SimpleNamespace(channel=lambda _: SimpleNamespace(call=world), artifact="K1")
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        answer = owner(settings, db, compute).handle(query)
        assert answer["complete"] and not answer["trading"]
        for name in ("applied_ns", "reconciled_ns"):
            answer["trace"].pop(name)
        tables = [
            db.execute("select * from " + t + " order by n").fetchall()
            for t in ("paper_frames", "paper_commands")
        ]
        data = tuple(tuple(map(tuple, t)) for t in tables)
        return (answer, data), (
            request_bytes,
            reply_bytes,
            len(encode(answer)),
            inspections,
            db.total_changes,
        )


def measure(owners, kernel, count, pairs):
    q = request(kernel, count)
    ref, metrics = execute(owners[0], kernel, q)
    assert len(ref[0]["rows"]) == count and ref[0]["snapshot"]["private"]["version"] == count
    for _ in range(3):
        for owner in owners:
            assert execute(owner, kernel, q) == (ref, metrics)
    timings = [[], []]
    with tempfile.TemporaryFile(mode="w+") as log:
        for n in range(pairs):
            for i in (n % 2, 1 - n % 2):
                start = now()
                value, sample = execute(owners[i], kernel, q)
                if value != ref or sample != metrics:
                    raise ValueError((i, n))
                print(i, n, *sample, now() - start, file=log, flush=True)
                timings[i].append(now() - start)

    def stats(seq):
        a = sorted(seq)
        return dict(
            total_ns=sum(a),
            p_ns=[a[math.ceil(f * pairs) - 1] for f in (0.5, 0.95, 0.99)],
            worst_ns=max(a),
        )

    return dict(
        events=count,
        pairs=pairs,
        per_run=dict(
            zip(
                ("kernel_out", "kernel_in", "result", "world_calls", "writes"), metrics, strict=True
            )
        ),
        baseline=stats(timings[0]),
        candidate=stats(timings[1]),
        paired_median_ns=statistics.median(b - a for a, b in zip(*timings, strict=True)),
        same=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--pairs", type=int, default=128)
    parser.add_argument("--events", type=int, default=96)
    args = parser.parse_args()
    if args.pairs < 1 or not 1 <= args.events <= 1024:
        parser.error("positive pairs, 1..1024 events")
    with Kernel(args.kernel) as k:
        result = measure((baseline(args.before), Paper), k, args.events, args.pairs)
    print(json.dumps(dict(result, host=platform.platform(), python=platform.python_version())))


if __name__ == "__main__":
    main()
