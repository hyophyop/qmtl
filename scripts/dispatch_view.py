"""Compare repeated reconciliation reads of one fixed, fully replayed journal."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from time import perf_counter_ns

from qmtl_runtime.dispatch import Journal

from .dispatch_cases import config, fact, prepared, record, request, send, trade


def measure(root: Path, kernel: Path, pairs: int = 32):
    order = request(n=5)
    events = [
        *prepared(order),
        send(order),
        trade(order, 5, 1, "F"),
        fact(8, "accepted", order=order["id"], post_only=False),
        trade(order, 9, 2, "G"),
        fact(10, "gap", market="X"),
    ]
    db = root / "reconcile.db"
    with Journal(db, kernel, config(), create=True) as owner:
        record(owner, events)
    runs = {"full": [], "same": []}
    with Journal(db, kernel, config()) as owner:
        sizes = []
        original = owner._kernel.exchange

        def counted(op, **params):
            reply = original(op, **params)
            sizes.append((reply.request_bytes + 1, reply.response_bytes))
            return reply

        owner._kernel.exchange = counted
        expected = owner.read()
        assert expected.frames[-1]["used"] == 3 and expected.frames[-1]["reserved"] == 2
        for i in range(pairs):
            for arm in ("full", "same") if i % 2 == 0 else ("same", "full"):
                sizes.clear()
                times = []
                start = perf_counter_ns()
                for _ in range(4):
                    if arm == "full":
                        owner._checkpoint = None
                    before = perf_counter_ns()
                    actual = owner.read()
                    times.append(perf_counter_ns() - before)
                    assert actual == expected
                elapsed = perf_counter_ns() - start
                assert len(sizes) == (4 if arm == "full" else 0)
                runs[arm].append(
                    dict(
                        read_ns=times,
                        total_ns=elapsed,
                        requests=sum(r for r, _ in sizes),
                        responses=sum(r for _, r in sizes),
                    )
                )
    return runs


def summary(rows):
    def quantile(values, percent):
        return sorted(values)[(len(values) * percent + 99) // 100 - 1]

    durations = [ns for row in rows for ns in row["read_ns"]]
    totals = [row["total_ns"] for row in rows]
    return dict(
        pairs=len(rows),
        read_p50_ns=quantile(durations, 50),
        read_p95_ns=quantile(durations, 95),
        four_p50_ns=quantile(totals, 50),
        four_p95_ns=quantile(totals, 95),
        request_bytes=sum(row["requests"] for row in rows),
        response_bytes=sum(row["responses"] for row in rows),
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        runs = measure(Path(root), Path(os.environ["QMTL_KERNEL"]))
    print(json.dumps({name: summary(rows) for name, rows in runs.items()}, sort_keys=True))
