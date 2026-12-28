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

from examples.python.operations import handler, repeated


def baseline(folder):
    if folder is None:
        return Paper
    module = util.spec_from_file_location("previous_owner", folder / "__init__.py")
    package = util.module_from_spec(module)
    sys.modules[module.name] = package
    module.loader.exec_module(package)
    return import_module("previous_owner.paper").Paper


def request(kernel, count, program=None):
    tape = example(gap=False)
    q = tape["events"][0]
    tape["events"] = [
        dict(q, seq=n + 41, ask=8 if n % 5 == 2 else 9, at=[n] * 3) for n in range(count)
    ]
    return prepare(kernel, tape, handler() if program is None else program)


def prepare(kernel, tape, program):
    strategy = program.wire()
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


def compare(left, right, pairs, *, sharing=False, check=None, reverse=False, clock=now):
    refs = [execute(*arm) for arm in (left, right)]
    if sharing:
        (a, (_, commands_a)), (b, (_, commands_b)) = (value for value, _ in refs)
        assert a["snapshot"] == b["snapshot"] and a["orders"] == b["orders"]
        assert commands_a == commands_b
        for before, after in zip(a["rows"], b["rows"], strict=True):
            x, y = before.copy(), after.copy()
            old, new = x.pop("calls"), y.pop("calls")
            assert x == y and len(old) == 2 and len(new) == 1
            assert all(
                {k: c[k] for k in ("operation", "arguments", "result", "received")}
                == {k: new[0][k] for k in ("operation", "arguments", "result", "received")}
                for c in old
            )
    else:
        assert refs[0] == refs[1]
    count = len(left[2]["dag"]["recording"]["events"])
    for (answer, _), _ in refs:
        assert len(answer["rows"]) == count
        if check is None:
            assert answer["snapshot"]["private"]["version"] == count
        else:
            check(answer["rows"])
    for _ in range(3):
        for arm, expected in zip((left, right), refs, strict=True):
            assert execute(*arm) == expected
    timings = [[], []]
    with tempfile.TemporaryFile(mode="w+") as log:
        for n in range(pairs):
            first = (n + reverse) % 2
            for i in (first, 1 - first):
                start = clock()
                trial = execute(*(left, right)[i])
                if trial != refs[i]:
                    raise ValueError((i, n))
                print(i, n, *trial[1], clock() - start, file=log, flush=True)
                timings[i].append(clock() - start)

    def costs(ref):
        (answer, (frames, _)), metrics = ref
        return dict(
            zip(
                ("kernel_out", "kernel_in", "result", "world_calls", "writes"), metrics, strict=True
            ),
            calls=sum(len(row.get("calls", [])) for row in answer["rows"]),
            stored_frames=sum(len(frame) for _, _, frame in frames),
        )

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
        per_run=costs(refs[0]),
        candidate_per_run=costs(refs[1]),
        baseline=stats(timings[0]),
        candidate=stats(timings[1]),
        paired_median_ns=statistics.median(b - a for a, b in zip(*timings, strict=True)),
        same=refs[0] == refs[1],
        same_decisions=True,
    )


def measure(owners, kernel, count, pairs):
    q = request(kernel, count)
    return compare((owners[0], kernel, q), (owners[1], kernel, q), pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel", type=Path)
    mode = parser.add_mutually_exclusive_group()
    parser.add_argument("--before", type=Path, help="Trusted predecessor qmtl_runtime directory")
    mode.add_argument(
        "--sharing", action="store_true", help="Same kernel, separate vs shared calls"
    )
    mode.add_argument("--previous-kernel", type=Path, help="Separate calls on both kernels")
    mode.add_argument(
        "--eligibility",
        choices=("required", "observed"),
        help="Fixed eleven-row recording with two absent observations",
    )
    parser.add_argument(
        "--reverse", action="store_true", help="Start the alternating run with the candidate"
    )
    parser.add_argument("--pairs", type=int, default=128)
    parser.add_argument("--events", type=int, default=96)
    args = parser.parse_args()
    if args.pairs < 1 or not 1 <= args.events <= 1024:
        parser.error("positive pairs, 1..1024 events")
    if args.reverse and not args.eligibility:
        parser.error("--reverse requires --eligibility")
    if args.sharing and args.before:
        parser.error("compare sharing with one owner")
    previous = baseline(args.before)
    with Kernel(args.kernel) as k:
        if args.eligibility:
            from examples.python.operations import confirm_bid
            from examples.python.optional_input import guarded, watch
            from scripts.optional_input_cases import bars, verify

            program = guarded(watch if args.eligibility == "observed" else confirm_bid)
            query = prepare(k, bars.tape(), program)
            result = compare(
                (previous, k, query),
                (Paper, k, query),
                args.pairs,
                check=lambda rows: verify(rows, args.eligibility),
                reverse=args.reverse,
            )
            result.update(eligibility=args.eligibility, reverse=args.reverse)
        elif args.sharing or args.previous_kernel:
            original = repeated()
            current = (Paper, k, request(k, args.events, original))
            if args.sharing:
                other = (Paper, k, request(k, args.events, original.share_calls()))
                result = compare(current, other, args.pairs, sharing=True)
            else:
                with Kernel(args.previous_kernel) as old:
                    prior = (previous, old, request(old, args.events, original))
                    assert prior[2] == current[2]
                    result = compare(prior, current, args.pairs)
        else:
            result = measure((previous, Paper), k, args.events, args.pairs)
    print(json.dumps(dict(result, host=platform.platform(), python=platform.python_version())))


if __name__ == "__main__":
    main()
