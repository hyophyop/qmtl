"""Durable producer generations. Each service is the only writer of its journal."""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3
import time
from .kernel import Kernel
from .transport import Failure, decode, encode, natural

SCHEMA = """
create table if not exists publication (
 feed text, n integer, generation integer not null check(generation>0),
 durable_ns integer, query_ns integer, primary key(feed,n),
 foreign key(feed,n) references events(feed,n)
);
create table if not exists acknowledgements (
 run text references subscriptions(run), n integer, ack_ns integer,
 primary key(run,n)
);
create table if not exists handoffs (
 feed text references feeds(feed), generation integer, reason text, at_ns integer,
 primary key(feed,generation)
);
"""


@dataclass(frozen=True, slots=True)
class Lease:
    feed: str
    generation: int

    def __post_init__(self):
        if natural(self.generation) == 0:
            raise Failure("invalid_generation", stage="publisher")


class Publications:
    """One lease per source. Observe each commit after the transaction returns."""

    def __init__(self, db: sqlite3.Connection, kernel: Kernel, project: str):
        self.db = db
        self.kernel = kernel
        self.project = project
        db.executescript(SCHEMA)
        existing = [Lease(*row) for row in db.execute("select feed,generation from feeds")]
        with db:
            for lease in existing:
                self._verify(lease)
                self._replace(lease, "restart")

    def _verify(self, active: Lease) -> None:
        feed = active.feed
        recorded = self.rows(feed)
        sample = self.kernel("sample", source_key=self.source(feed))
        transfers = self.db.execute(
            "select count(*),min(generation),max(generation) from handoffs where feed=?", (feed,)
        ).fetchone()
        expected = (
            (0, None, None) if active.generation == 1 else (active.generation - 1, 2, active.generation)
        )
        if recorded != sample[: len(recorded)] or tuple(transfers) != expected:
            raise Failure("invalid_checkpoint", stage="source")
        stamps = self.db.execute(
            "select n,generation from publication where feed=? order by n", (feed,)
        )
        last_n, previous = None, 1
        for n, generation in stamps:
            if (
                last_n is not None and n != last_n + 1
            ) or not previous <= generation <= active.generation:
                raise Failure("invalid_checkpoint", stage="generation")
            last_n, previous = n, generation
        # A migrated v1 prefix has no publication stamps.
        if last_n is not None and last_n != len(recorded):
            raise Failure("invalid_checkpoint", stage="publication")
        for boundary, ack in self.db.execute(
            "select boundary,ack from subscriptions where feed=?", (feed,)
        ):
            if not 0 < boundary <= len(recorded) or not 0 <= ack <= len(recorded):
                raise Failure("invalid_checkpoint", stage="subscription")

    def source(self, feed: str) -> list:
        return ["demo", feed, 1, self.project]

    def current(self, feed: str) -> Lease:
        row = self.db.execute("select generation from feeds where feed=?", (feed,)).fetchone()
        if not row:
            raise Failure("not_found", stage="publisher")
        return Lease(feed, row[0])

    def _replace(self, old: Lease, reason: str) -> Lease:
        active = self.current(old.feed)
        replacement = Lease(
            old.feed, self.kernel("transfer", active=active.generation, offered=old.generation)
        )
        if (
            self.db.execute(
                "update feeds set generation=? where feed=? and generation=?",
                (replacement.generation, old.feed, old.generation),
            ).rowcount
            != 1
        ):
            raise Failure("ownership_lost", stage="publisher")
        self.db.execute(
            "insert into handoffs values(?,?,?,?)",
            (old.feed, replacement.generation, reason, time.time_ns()),
        )
        return replacement

    def transfer(self, old: Lease) -> Lease:
        with self.db:
            return self._replace(old, "transfer")

    def rows(self, feed: str) -> list[list[int]]:
        records = list(self.db.execute("select n,row from events where feed=? order by n", (feed,)))
        payloads = [decode(r["row"]) for r in records]
        if any(
            not isinstance(r, list) or len(r) != 4 or r[0] != i or records[i - 1]["n"] != i
            for i, r in enumerate(payloads, 1)
        ):
            raise Failure("invalid_checkpoint", stage="events")
        return payloads

    def append(self, ticket: Lease, rows: list[list[int]]) -> str:
        # The process holds the single-writer lease for this database. The
        # transaction additionally checks the generation at the write boundary.
        feed = ticket.feed
        active = self.current(feed)
        new = self.kernel(
            "append",
            source_key=self.source(feed),
            active=active.generation,
            offered=ticket.generation,
            recorded=self.rows(feed),
            batch=rows,
        )
        if not new:
            return "duplicate"
        if new[-1][0] > 20:
            raise Failure("invalid_quote", stage="publisher")
        accepted = time.time_ns()
        with self.db:
            self.db.execute("begin immediate")
            if self.current(feed) != ticket:
                raise Failure("ownership_lost", stage="publisher")
            self.db.executemany(
                "insert into events values(?,?,?,?)", ((feed, r[0], encode(r), accepted) for r in new)
            )
            self.db.executemany(
                "insert into publication(feed,n,generation) values(?,?,?)",
                ((feed, r[0], ticket.generation) for r in new),
            )
        observed = time.time_ns()
        with self.db:
            self.db.execute(
                "update publication set durable_ns=? where feed=? and n between ? and ?",
                (observed, feed, new[0][0], new[-1][0]),
            )
        return "appended"

    def visible(self, feed: str, stored: list[list[int]]) -> None:
        if not stored:
            return
        # A row beyond a hole can be visible before the contiguous position advances.
        outstanding = {
            n
            for (n,) in self.db.execute(
                "select n from publication where feed=? and query_ns is null", (feed,)
            )
        }
        matching = outstanding.intersection(row[0] for row in stored)
        if matching:
            observed = time.time_ns()
            with self.db:
                self.db.executemany(
                    "update publication set query_ns=? where feed=? and n=?",
                    ((observed, feed, n) for n in matching),
                )

    def checkpoint(self, feed: str, run: str) -> dict:
        row = self.db.execute(
            "select boundary,ack from subscriptions where run=? and feed=?", (run, feed)
        ).fetchone()
        if not row:
            raise Failure("invalid_checkpoint", stage="ack")
        return dict(row)

    def acknowledge(self, feed: str, run: str, n: int) -> int:
        previous = self.checkpoint(feed, run)["ack"]
        if n <= previous:
            return previous
        natural(n, upper=len(self.rows(feed)))
        with self.db:
            self.db.execute("update subscriptions set ack=? where run=? and feed=?", (n, run, feed))
            self.db.executemany(
                "insert into acknowledgements(run,n) values(?,?)",
                ((run, i) for i in range(previous + 1, n + 1)),
            )
            if self.checkpoint(feed, run)["ack"] != n:
                raise Failure("invalid_checkpoint", stage="ack")
        with self.db:
            self.db.execute(
                "update acknowledgements set ack_ns=? where run=? and n between ? and ?",
                (time.time_ns(), run, previous + 1, n),
            )
            if self.checkpoint(feed, run)["ack"] != n:
                raise Failure("invalid_checkpoint", stage="ack")
        return n

    def trace(self, feed: str, run: str) -> dict:
        active = self.current(feed)
        rows = self.db.execute(
            """select e.n,e.row,e.accepted_ns,p.generation,p.durable_ns,
                         p.query_ns,a.ack_ns from events e left join publication p
                         on (e.feed=p.feed and e.n=p.n)
                         left join acknowledgements a on a.run=? and a.n=e.n
                         where e.feed=? order by e.n""",
            (run, feed),
        )
        events = [{**dict(r), "row": decode(r["row"])} for r in rows]
        binding = self.db.execute(
            "select * from subscriptions where run=? and feed=?", (run, feed)
        ).fetchone()
        changes = self.db.execute(
            "select generation,reason,at_ns from handoffs where feed=? order by generation", (feed,)
        )
        return {
            "source_key": self.source(feed),
            "generation": active.generation,
            "handoffs": [dict(c) for c in changes],
            "binding": dict(binding) if binding else None,
            "events": events,
        }
