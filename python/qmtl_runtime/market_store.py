"""DAG-owned selections and consumer commits in the project's WAL/FULL journal."""

from __future__ import annotations

import sqlite3
from queue import Empty, Full, LifoQueue
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256

from .market_history import (
    Clock,
    Decision,
    Event,
    History,
    Interruption,
    observe,
    recovery,
)
from .market_plan import Market
from .market_stream import Pick, Quote
from .transport import Failure, decode, encode, identifier, natural

DDL = """
create table if not exists market_jobs (
 run text primary key, phase text not null, seal text not null
);
create table if not exists market_tails (
 run text references market_jobs(run), symbol text, entries integer not null, digest text not null,
 primary key(run,symbol)
) without rowid;
create table if not exists market_log (
 run text, symbol text, ordinal integer, source_id integer,
 kind text not null, body blob not null, digest text not null,
 primary key(run,symbol,ordinal),
 foreign key(run,symbol) references market_tails(run,symbol)
) without rowid;
create unique index if not exists market_updates on market_log(run,symbol,source_id)
 where source_id is not null;
"""


class Phase(str, Enum):
    PLANNED = "planned"
    STARTED = "started"
    COMPLETE = "complete"


@dataclass(frozen=True, slots=True)
class Job:
    run: str
    subject: str
    artifact: str
    plan: Market
    binding: str = field(init=False, repr=False)

    def __post_init__(self):
        for item in (self.run, self.subject, self.artifact):
            identifier(item)
        if not isinstance(self.plan, Market):
            raise Failure("invalid_input", stage="market")

        binding = sha256(
            encode(
                dict(
                    run=self.run,
                    subject=self.subject,
                    artifact=self.artifact,
                    plan=self.plan.plan(),
                    clock="utc_us_monotonic_anchor",
                    policy=1,
                )
            )
        ).hexdigest()
        object.__setattr__(self, "binding", binding)

    def seal(self, tag: str) -> str:
        return sha256(encode([self.binding, tag])).hexdigest()


def check_job(db: sqlite3.Connection, job: Job, *, initial: bool) -> Phase:
    row = db.execute("select phase,seal from market_jobs where run=?", (job.run,)).fetchone()
    if row is None:
        if not initial:
            raise recovery()
        phase = Phase.PLANNED
        with db:
            db.execute(
                "insert into market_jobs values(?,?,?)",
                (job.run, phase.value, job.seal(phase.value)),
            )
            db.executemany(
                "insert into market_tails values(?,?,0,?)",
                ((job.run, name, job.seal("symbol-" + name)) for name in job.plan.source.symbols),
            )
        return phase
    try:
        phase = Phase(row[0])
    except ValueError as exc:
        raise recovery() from exc
    if row[1] != job.seal(phase.value):
        raise recovery()
    return phase


def change(db: sqlite3.Connection, job: Job, before: Phase, after: Phase):
    if before == after:
        return
    if before == Phase.COMPLETE or after == Phase.PLANNED:
        raise recovery()
    with db:
        result = db.execute(
            "update market_jobs set phase=?,seal=? where run=? and seal=? and phase=?",
            (after.value, job.seal(after.value), job.run, job.seal(before.value), before.value),
        )
        if result.rowcount != 1:
            raise recovery()


@dataclass(frozen=True, slots=True)
class Checkpoint:
    entries: int
    digest: str
    history: History


KINDS = {"pick": Pick, "apply": Decision, "hold": Interruption}
NAMES = {t: k for k, t in KINDS.items()}
# Column order is a storage contract. Preserve named fields on the public trace.
COLUMNS = {
    "pick": (
        "quote",
        "connection",
        "generation",
        "session",
        "owner_order",
        "received_us",
        "selected_us",
        "source_us",
    ),
    "apply": (
        "update",
        "order",
        "applied_us",
        "completed_us",
        "send_check_us",
        "expires_us",
        "outcome",
    ),
}


def _row(event: Event) -> tuple[int | None, str, bytes]:
    kind = NAMES[type(event)]
    named = event.wire()
    body = [named[key] for key in COLUMNS[kind]] if kind in COLUMNS else named
    return event.quote.update if isinstance(event, Pick) else None, kind, encode(body)


def _event(kind: str, body: bytes) -> Event:
    value = decode(body)
    if isinstance(value, list) and kind in COLUMNS:
        value = dict(zip(COLUMNS[kind], value, strict=True))
    event = KINDS[kind].parse(value)
    # Early M10 recordings used named fields. Never alter an existing chain.
    if _row(event)[2] != body and encode(event.wire()) != body:
        raise recovery()
    return event


def _extend(digest: str, kind: str, body: bytes) -> str:
    return sha256(digest.encode("ascii") + kind.encode("ascii") + body).hexdigest()


def _tail(db: sqlite3.Connection, job: Job, name: str):
    row = db.execute(
        "select entries,digest from market_tails where run=? and symbol=?", (job.run, name)
    ).fetchone()
    if row is None:
        raise recovery()
    return natural(row[0]), row[1]


def verify(db: sqlite3.Connection, job: Job, name: str, expected: Checkpoint) -> None:
    if _tail(db, job, name) != (expected.entries, expected.digest):
        raise recovery(expected.entries)
    tip = db.execute(
        "select ordinal,digest from market_log where run=? and symbol=? order by ordinal desc limit 1",
        (job.run, name),
    ).fetchone()
    if (
        tip is None
        and expected.entries
        or tip is not None
        and tuple(tip) != (expected.entries, expected.digest)
    ):
        raise recovery(expected.entries)


def replay(db: sqlite3.Connection, job: Job, name: str) -> Checkpoint:
    """Check the ordered chain AND its anchor. A missing suffix isn't a shorter run."""
    index = 0
    total = None
    try:
        total, seal = _tail(db, job, name)
        digest = job.seal("symbol-" + name)
        state = History()
        rows = db.execute(
            "select ordinal,source_id,kind,body,digest from market_log "
            "where run=? and symbol=? order by ordinal",
            (job.run, name),
        )
        for ordinal, source_id, kind, body, stored in rows:
            if ordinal != index + 1 or _extend(digest, kind, body) != stored:
                raise recovery()
            event = _event(kind, body)
            if (event.quote.update if isinstance(event, Pick) else None) != source_id:
                raise recovery()
            state = state.append(job.plan, name, event)
            digest = stored
            index = ordinal
        if total != index or seal != digest:
            raise recovery()
        return Checkpoint(index, digest, state)
    except (Failure, KeyError, ValueError, TypeError, AttributeError, sqlite3.Error) as exc:
        raise recovery(index + 1, total) from exc


def selected(db: sqlite3.Connection, job: Job, name: str, update: int) -> Quote | None:
    row = db.execute(
        "select body from market_log where run=? and symbol=? and source_id=?",
        (job.run, name, update),
    ).fetchone()
    if row is None:
        return None
    try:
        pick = _event("pick", row[0])
    except (KeyError, ValueError, TypeError) as exc:
        raise recovery(update, update) from exc
    if not isinstance(pick, Pick) or (pick.quote.name, pick.quote.update) != (name, update):
        raise recovery(update, update)
    return pick.quote


def record(
    db: sqlite3.Connection, job: Job, name: str, before: Checkpoint, events: tuple[Event, ...]
) -> Checkpoint:
    if not events:
        return before
    state = before.history
    rows = []
    digest = before.digest
    index = before.entries
    for event in events:
        state = state.append(job.plan, name, event)
        source_id, kind, body = _row(event)
        index += 1
        digest = _extend(digest, kind, body)
        rows.append((job.run, name, index, source_id, kind, body, digest))
    with db:
        moved = db.execute(
            "update market_tails set entries=?,digest=? "
            "where run=? and symbol=? and entries=? and digest=?",
            (index, digest, job.run, name, before.entries, before.digest),
        )
        if moved.rowcount != 1:
            raise recovery(before.entries + 1, index)
        db.executemany("insert into market_log values(?,?,?,?,?,?,?)", rows)
    return Checkpoint(index, digest, state)


def commit_pending(
    db: sqlite3.Connection, job: Job, name: str, before: Checkpoint, clock: Clock
) -> Checkpoint:
    picks = before.history.pending
    decisions = tuple(
        observe(job.plan, pick, i, clock) for i, pick in enumerate(picks, before.history.count + 1)
    )
    return record(db, job, name, before, decisions)


def _open(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=2, check_same_thread=False)
    try:
        db.execute("pragma synchronous=full")
        db.execute("pragma foreign_keys=on")
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def writer(path: str):
    db = _open(path)
    try:
        yield db
    finally:
        db.close()


class Writers:
    """Bound idle handles, not lanes. The holder alone owns its SQLite connection."""

    def __init__(self, path: str):
        self.path = path
        self.idle: LifoQueue[sqlite3.Connection] = LifoQueue(maxsize=8)

    @contextmanager
    def borrow(self):
        try:
            db = self.idle.get_nowait()
        except Empty:
            db = _open(self.path)
        try:
            yield db
        except BaseException:
            db.close()
            raise
        else:
            try:
                self.idle.put_nowait(db)
            except Full:
                db.close()

    def close(self):
        while True:
            try:
                self.idle.get_nowait().close()
            except Empty:
                return
