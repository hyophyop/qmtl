"""Time three bounded history reads and two full reconciliations on a fixed recording."""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from qmtl_runtime.market_plan import Binance
from qmtl_runtime.market_store import (
    Job,
    Phase,
    change,
    check_job,
    commit_pending,
    record,
    replay,
    writer,
)
from qmtl_runtime.market_stream import Pick, Quote, Route
from qmtl_runtime.markets import Markets

NAME = "BTCUSDT"
EXPECTED = "810770b49c99bd887828f455faa43b805910d3f9563cce20d696fc0836f18591"


def pick(i: int) -> Pick:
    q = Quote.parse(dict(s=NAME, u=i, b="100.01", B="1", a="100.03", A="2"))
    return Pick(q, Route(1, 1), "binance-spot", i, i, i + 1)


def seed(db, job):
    phase = check_job(db, job, initial=True)
    cut = replay(db, job, NAME)
    for first in range(1, 30_001, 60):
        batch = tuple(pick(i) for i in range(first, first + 60))
        selected = record(db, job, NAME, cut, batch)
        cut = commit_pending(db, job, NAME, selected, lambda t=first + 64: t)
    change(db, job, phase, Phase.COMPLETE)
    if cut.entries != 60_000 or cut.digest != EXPECTED:
        raise ValueError("different recording")
    return cut


def grant(subject, world, op):
    return dict(read=(subject, world, op) == ("A", "research", "lookup"), version=1)


def benchmark(db, service):
    job = Job("A", "A", "artifact", Binance.book_ticker(NAME).latest(1_000_000, 1))
    cut = seed(db, job)
    base = dict(
        op="market",
        subject=job.subject,
        run=job.run,
        world="research",
        artifact=job.artifact,
        plan=job.plan.plan(),
        initial=False,
    )

    def measure(operation, **params):
        request = dict(base, operation=operation, **params)
        start = perf_counter_ns()
        answer = service.handle(request)
        return (perf_counter_ns() - start) / 1000, answer

    cursor = None
    pages = []
    for after in range(0, 192, 64):
        elapsed, result = measure("trace", page=dict(symbol=NAME, limit=64, cursor=cursor))
        page = result["trace"]["page"]
        if (page["after"], page["digest"], len(page["rows"])) != (after, cut.digest, 64):
            raise ValueError("different page")
        pages.append(elapsed)
        cursor = page["next"]
    return dict(
        rows=cut.entries,
        digest=cut.digest,
        page_us=pages,
        lookup_us=measure("lookup")[0],
        trace_us=measure("trace")[0],
    )


def main():
    with TemporaryDirectory() as root, writer(str(Path(root) / "quotes.db")) as db:
        db.execute("PRAGMA journal_mode=WAL")
        with closing(Markets(db, "artifact", grant)) as service:
            print(json.dumps(benchmark(db, service)))


if __name__ == "__main__":
    main()
