"""Durable event authority. The QuestDB writer follows the committed log."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass

from .config import Settings
from .kernel import Kernel
from .publication import Publications, Lease
from .storage import Quest
from .transport import Failure, fields, identifier, natural

DDL = """
create table if not exists feeds (
 feed text primary key, owner text not null, profile text not null, started_ns integer not null,
 released_ns integer, length integer not null, generation integer not null, unique(owner, feed)
);
create table if not exists events (
 feed text references feeds(feed), n integer, row blob not null, accepted_ns integer not null,
 primary key(feed,n)
);
create table if not exists subscriptions (
 run text primary key, feed text not null references feeds(feed), boundary integer not null,
 ack integer not null default 0
);
"""
GUIDED_PREFIX = 13
PERIOD_NS = 50_000_000


def due(profile: str, total: int, started: int, released: int | None, now: int) -> int:
    if profile == "continuous":
        return min(total, 1 + max(0, now - started) // PERIOD_NS)
    if released is None:
        return min(total, GUIDED_PREFIX)
    return min(total, GUIDED_PREFIX + 1 + max(0, now - released) // PERIOD_NS)


def missing_rows(
    events: list[list[int]], stored: list[list[int]], delay: int | None
) -> list[list[int]]:
    """Reject divergent storage, including a conflicting suffix beyond a hole."""
    expected = {r[0]: r for r in events}
    if any(
        not isinstance(row, list)
        or len(row) != 4
        or any(type(v) is not int for v in row)
        or expected.get(row[0]) != row
        for row in stored
    ):
        raise Failure("conflict", stage="questdb")
    present = {r[0] for r in stored}
    return [r for r in events if r[0] not in present and r[0] != delay]


@dataclass(frozen=True, slots=True)
class Interruption:
    delay: int | None = None
    lag_after: int | None = None
    omit: int | None = None
    conflict: int | None = None

    @classmethod
    def parse(cls, raw: dict) -> Interruption:
        fields(raw, set(), {"delay", "omit", "conflict", "lag_after"})
        if any(natural(n, upper=4096) == 0 for n in raw.values()):
            raise Failure("invalid_input")
        return cls(**raw)

    def writable(self, missing: list[list[int]]) -> list[list[int]]:
        if self.lag_after is None:
            return missing
        return [r for r in missing if r[0] <= self.lag_after]

    def delivery(self, rows: list[list[int]]) -> list[list[int]]:
        return [
            row if row[0] != self.conflict else [*row[:3], row[3] + 1]
            for row in rows
            if row[0] != self.omit
        ]


class Events:
    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel):
        self.settings = settings
        self.db = db
        self.kernel = kernel
        self.quest = Quest(settings.dependencies["questdb"])
        self.interrupt = Interruption()
        self.dirty: set[str] = set()
        self.last_error: str | None = None
        self.last_flush = 0.0
        db.executescript(DDL)
        self.log = Publications(db, kernel, settings.project)
        self.dirty.update(row[0] for row in db.execute("select feed from feeds"))
        try:
            self.quest.prepare()
        except Failure as error:
            self.last_error = error.code

    def _key(self, feed: str) -> list:
        return self.log.source(feed)

    def _source(self, feed: str) -> sqlite3.Row:
        row = self.db.execute("select * from feeds where feed=?", (feed,)).fetchone()
        if row is None:
            raise Failure("not_found", stage="events")
        return row

    def _rows(self, feed: str) -> list[list[int]]:
        return self.log.rows(feed)

    def _create(self, feed: str, owner: str) -> None:
        total = len(self.kernel("sample", source_key=self._key(feed)))
        with self.db:
            self.db.execute(
                "insert or ignore into feeds values (?,?,?,?,null,?,1)",
                (feed, owner, self.settings.feed, time.time_ns(), total),
            )
            row = self._source(feed)
            if (row["owner"], row["profile"], row["length"]) != (owner, self.settings.feed, total):
                raise Failure("configuration_mismatch", stage="publisher")
        self._produce(row)

    def _produce(self, source: sqlite3.Row) -> None:
        now = time.time_ns()
        feed = source["feed"]
        target = due(
            source["profile"], source["length"], source["started_ns"], source["released_ns"], now
        )
        start = self.db.execute("select count(*) from events where feed=?", (feed,)).fetchone()[0]
        if start >= target:
            return
        new = self.kernel("sample", source_key=self._key(feed))[start:target]
        self.log.append(Lease(feed, source["generation"]), new)
        self.dirty.add(feed)

    def _compared(self, feed: str, rows: list[list[int]]) -> tuple[list[list[int]], list[list[int]]]:
        stored = self.quest.history(feed)
        missing = missing_rows(rows, stored, self.interrupt.delay)
        self.log.visible(feed, stored)
        return stored, missing

    def _sync(self, feed: str, *, wait: float) -> None:
        rows = self._rows(feed)

        def remaining():
            _, pending = self._compared(feed, rows)
            return self.interrupt.writable(pending)

        missing = remaining()
        if missing:
            self.quest.append(feed, missing)
        deadline = time.monotonic() + wait
        while missing and time.monotonic() < deadline:
            time.sleep(0.01)
            missing = remaining()
        if not missing:
            self.dirty.discard(feed)

    def _position(self, feed: str) -> dict:
        rows = self._rows(feed)
        src = self._source(feed)
        result = {
            "source_key": self._key(feed),
            "published": len(rows),
            "length": src["length"],
            "sample": rows[:3],
            "profile": src["profile"],
            "generation": src["generation"],
        }
        try:
            stored, _ = self._compared(feed, rows)
        except Failure as error:
            if error.code != "storage_unavailable":
                raise
            return {**result, "storage": False, "contiguous": None, "max_seen": None, "missing": None}
        pos = self.kernel("position", source_key=self._key(feed), rows=stored)
        return {**result, "storage": True, **pos}

    def _pin(self, feed: str, run: str) -> dict:
        prior = self.db.execute("select * from subscriptions where run=?", (run,)).fetchone()
        if prior:
            if prior["feed"] != feed:
                raise Failure("request_conflict", stage="subscription")
            return dict(prior)
        position = self._position(feed)
        if not position["storage"]:
            raise Failure("storage_unavailable", stage="questdb", context=position)
        h = position["contiguous"]
        if (
            not h
            or position["missing"]
            or (position["profile"] == "guided" and h < position["published"])
        ):
            raise Failure("waiting_history", stage="subscription", context=position)
        # Pin and release are one commit. A retry uses the same history cut
        # even if the database has meanwhile caught up to the live source.
        with self.db:
            self.db.execute(
                "insert into subscriptions (run,feed,boundary) values(?,?,?)", (run, feed, h)
            )
            self.db.execute(
                "update feeds set released_ns=coalesce(released_ns,?) where feed=?",
                (time.time_ns(), feed),
            )
        return {"run": run, "feed": feed, "boundary": h, "ack": 0}

    def _delivery(self, feed: str, run: str) -> dict:
        binding = self._pin(feed, run)
        position = self._position(feed)
        boundary = binding["boundary"]
        if not position["storage"]:
            raise Failure("storage_unavailable", stage="questdb")
        if position["contiguous"] < boundary:
            raise Failure("waiting_history", stage="delivery")
        rows = self._rows(feed)
        live = self.interrupt.delivery(rows[max(0, boundary - 2) :])
        return {
            **binding,
            "source_key": self._key(feed),
            "length": position["length"],
            "published": position["published"],
            "history": position["history"][:boundary],
            "live": live,
            "storage_position": position["contiguous"],
        }

    def tick(self) -> None:
        for source in list(self.db.execute("select * from feeds")):
            self._produce(source)
        if self.dirty and time.monotonic() - self.last_flush >= (0.5 if self.last_error else 0.05):
            self.last_flush = time.monotonic()
            try:
                if self.last_error:
                    self.quest.prepare()
                for feed in tuple(self.dirty):
                    self._sync(feed, wait=0)
                self.last_error = None
            except Failure as error:
                self.last_error = error.code

    def handle(self, peer: str, request: dict, admin: bool) -> dict:
        op = request["op"]
        if admin:
            if op in ("transfer", "append"):
                fields(
                    request,
                    {"op", "feed", "generation"} | ({"n", "offset"} if op == "append" else set()),
                )
                feed = identifier(request["feed"])
                lease = Lease(feed, request["generation"])
                if op == "transfer":
                    self.log.transfer(lease)
                    result = "transferred"
                else:
                    sample = self.kernel("sample", source_key=self._key(feed))
                    n = natural(request["n"], upper=len(sample))
                    if not n:
                        raise Failure("invalid_input")
                    row = sample[n - 1]
                    offset = natural(request["offset"], upper=1)
                    if offset and n > len(self._rows(feed)):
                        raise Failure("invalid_quote")
                    offered = [*row[:3], row[3] + offset]
                    result = self.log.append(lease, [offered])
                    if result == "appended":
                        self.dirty.add(feed)
                return {
                    "decision": result,
                    "generation": self.log.current(feed).generation,
                    "published": len(self._rows(feed)),
                }
            if op == "interrupt":
                fields(request, {"op", "fault"})
                self.interrupt = Interruption.parse(request["fault"])
                self.dirty.update(r[0] for r in self.db.execute("select feed from feeds"))
                return {"applied": True}
            if op == "inspect":
                return {
                    "feeds": self.db.execute("select count(*) from feeds").fetchone()[0],
                    "events": self.db.execute("select count(*) from events").fetchone()[0],
                    "bindings": [dict(r) for r in self.db.execute("select * from subscriptions")],
                }
            raise Failure("forbidden")
        if op == "status":
            fields(request, {"op"})
            try:
                self.quest.check()
                stored = True
            except Failure:
                stored = False
            return {
                "events": True,
                "storage": stored,
                "engine": "questdb_wal",
                "event_log": "sqlite_wal_full",
                "pending": len(self.dirty),
            }
        fields(request, {"op", "feed"}, {"owner", "run", "position"})
        feed = identifier(request["feed"])
        if op == "publish":
            fields(request, {"op", "feed", "owner"})
            self._create(feed, identifier(request["owner"]))
            try:
                self._sync(feed, wait=1)
            except Failure as error:
                self.last_error = error.code
                if error.code != "storage_unavailable":
                    raise
            return self._position(feed)
        if op == "position":
            return self._position(feed)
        if op == "trace":
            fields(request, {"op", "feed", "run"})
            position = self._position(feed)
            return {**self.log.trace(feed, identifier(request["run"])), "position": position}
        if op == "delivery":
            fields(request, {"op", "feed", "run"})
            return self._delivery(feed, identifier(request["run"]))
        if op == "checkpoint":
            fields(request, {"op", "feed", "run"})
            return self.log.checkpoint(feed, identifier(request["run"]))
        if op == "ack":
            fields(request, {"op", "feed", "run", "position"})
            n = natural(request["position"])
            return {"ack": self.log.acknowledge(feed, identifier(request["run"]), n)}
        raise Failure("unsupported_operation")
