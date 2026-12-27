"""DAG-owned selections and consumer commits in the project's WAL/FULL journal."""

from __future__ import annotations

import sqlite3
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
from threading import Lock

from .market_history import (
    EVENT_TYPES,
    Clock,
    Event,
    History,
    Interruption,
    observe,
    recovery,
)
from .market_plan import Cursor, HistoryQuery, Market
from .market_stream import Pick, Quote, Route
from .transport import Failure, decode, encode, identifier, natural

DDL = """
create table if not exists market_path_sequence (
 id integer primary key check(id=1),
 generation integer not null check(typeof(generation)='integer' and generation>0)
);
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


NAMES = {t: k for k, t in EVENT_TYPES.items()}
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
    event = EVENT_TYPES[kind].parse(value)
    # Early M10 recordings used named fields. Never alter an existing chain.
    if _row(event)[2] != body and encode(event.wire()) != body:
        raise recovery()
    return event


def _legacy_generation(db: sqlite3.Connection) -> int:
    # Read pre-sequence history once on upgrade, accepting both stored encodings.
    last = 0
    try:
        for kind, body in db.execute("select kind,body from market_log where kind != 'apply'"):
            event = _event(kind, body)
            if isinstance(event, Interruption):
                copy = event.evidence
            elif isinstance(event, Pick):
                copy = event
            else:
                raise recovery()
            if copy is not None:
                last = max(last, copy.path.generation)
    except (KeyError, TypeError, ValueError, AttributeError, Failure) as exc:
        raise recovery() from exc
    return last


def next_route(connection: int, now_us: int, last: int) -> Route:
    if natural(last) == 2**63 - 1:
        raise recovery()
    return Route(connection, max(natural(now_us), last + 1))


def allocate_route(db: sqlite3.Connection, connection: int, now_us: int) -> Route:
    """Use the same writer transaction as the attempt charge, also on restart."""
    prior = db.execute("select generation from market_path_sequence where id=1").fetchone()
    path = next_route(connection, now_us, prior[0] if prior else _legacy_generation(db))
    db.execute(
        "insert into market_path_sequence values(1,?) "
        "on conflict(id) do update set generation=excluded.generation",
        (path.generation,),
    )
    current = db.execute("select generation from market_path_sequence where id=1").fetchone()
    if current is None or current[0] != path.generation:
        raise recovery()
    return path


def _extend(digest: str, kind: str, body: bytes) -> str:
    return sha256(digest.encode("ascii") + kind.encode("ascii") + body).hexdigest()


def _tail(db: sqlite3.Connection, job: Job, name: str):
    row = db.execute(
        "select entries,digest from market_tails where run=? and symbol=?", (job.run, name)
    ).fetchone()
    if row is None:
        raise recovery()
    try:
        entries = natural(row[0])
    except Failure as exc:
        raise recovery() from exc
    if not isinstance(row[1], str) or len(row[1]) != 64:
        raise recovery(entries, entries)
    return entries, row[1]


def verify(db: sqlite3.Connection, job: Job, name: str, expected: Checkpoint) -> None:
    if _confirmed_tail(db, job, name) != (expected.entries, expected.digest):
        raise recovery(expected.entries)


def _confirmed_tail(db: sqlite3.Connection, job: Job, name: str) -> tuple[int, str]:
    """Check the independent anchor as well as the last extant row."""
    total, digest = _tail(db, job, name)
    row = db.execute(
        "select ordinal,digest from market_log where run=? and symbol=? order by ordinal desc limit 1",
        (job.run, name),
    ).fetchone()
    tip = tuple(row) if row else (0, job.seal("symbol-" + name))
    if tip != (total, digest):
        first = total if tip[0] == total else min(total, tip[0]) + 1
        raise recovery(first, max(total, tip[0]))
    return total, digest


def _rows(db: sqlite3.Connection, job: Job, name: str, after: int, end: int, previous: str):
    index = after
    try:
        records = db.execute(
            "select ordinal,source_id,kind,body,digest from market_log "
            "where run=? and symbol=? and ordinal>? and ordinal<=? order by ordinal",
            (job.run, name, after, end),
        )
        for ordinal, source_id, kind, body, stored in records:
            if ordinal != index + 1 or _extend(previous, kind, body) != stored:
                raise recovery()
            event = _event(kind, body)
            if (event.quote.update if isinstance(event, Pick) else None) != source_id:
                raise recovery()
            yield ordinal, kind, event, stored
            index, previous = ordinal, stored
        if index != end:
            raise recovery()
    except (Failure, KeyError, ValueError, TypeError, AttributeError, sqlite3.Error) as exc:
        raise recovery(index + 1, end) from exc


def replay(db: sqlite3.Connection, job: Job, name: str) -> Checkpoint:
    """Validate every transition for recovery, not only the final selection."""
    total, seal = _confirmed_tail(db, job, name)
    state = History()
    seed = job.seal("symbol-" + name)
    for ordinal, _, event, _ in _rows(db, job, name, 0, total, seed):
        try:
            state = state.append(job.plan, name, event)
        except Failure as exc:
            raise recovery(ordinal, total) from exc
    return Checkpoint(total, seal, state)


def _check_point(db: sqlite3.Connection, run: str, name: str, ordinal: int, digest: str) -> None:
    row = db.execute(
        "select digest from market_log where run=? and symbol=? and ordinal=?", (run, name, ordinal)
    ).fetchone()
    if not row:
        raise recovery(ordinal, ordinal)
    if row[0] != digest:
        raise Failure("invalid_checkpoint", stage="market")


def history_page(db: sqlite3.Connection, job: Job, query: HistoryQuery) -> dict:
    """Read a bounded range in the caller's snapshot. A cursor grants no access."""
    query.check(job.run, job.plan.source)
    name = query.name
    through, digest = _confirmed_tail(db, job, name)
    previous = job.seal("symbol-" + name)
    cursor = query.cursor
    if cursor:
        if cursor.through > through:
            raise recovery(through + 1, cursor.through)
        through, digest, previous = cursor.through, cursor.digest, cursor.previous
        _check_point(db, job.run, name, cursor.after, previous)
        _check_point(db, job.run, name, through, digest)
    end = min(through, query.after + query.limit)
    rows = [
        dict(ordinal=i, kind=k, value=event.wire(), digest=seal)
        for i, k, event, seal in _rows(db, job, name, query.after, end, previous)
    ]
    following = None
    if end < through:
        following = Cursor(job.run, name, end, rows[-1]["digest"], through, digest).wire()
    return dict(
        symbol=name, after=query.after, through=through, digest=digest, rows=rows, next=following
    )


def selected(db: sqlite3.Connection, job: Job, name: str, update: int) -> Quote | None:
    row = db.execute(
        "select body from market_log where run=? and symbol=? and source_id=?",
        (job.run, name, update),
    ).fetchone()
    if row is None:
        return None
    try:
        pick = _event("pick", row[0])
    except (Failure, KeyError, ValueError, TypeError, AttributeError) as exc:
        raise recovery(update, update) from exc
    if not isinstance(pick, Pick) or (pick.quote.name, pick.quote.update) != (name, update):
        raise recovery(update, update)
    return pick.quote


@dataclass(frozen=True, slots=True)
class Write:
    """One consumer's immutable prefix. Compare its own tail under the writer."""

    before: Checkpoint
    after: Checkpoint
    rows: tuple[tuple, ...]

    def persist(self, db: sqlite3.Connection):
        run, name = self.rows[0][:2]
        moved = db.execute(
            "update market_tails set entries=?,digest=? "
            "where run=? and symbol=? and entries=? and digest=?",
            (
                self.after.entries,
                self.after.digest,
                run,
                name,
                self.before.entries,
                self.before.digest,
            ),
        )
        if moved.rowcount != 1:
            raise recovery(self.before.entries + 1, self.after.entries)
        db.executemany("insert into market_log values(?,?,?,?,?,?,?)", self.rows)


def stage(job: Job, name: str, before: Checkpoint, events: tuple[Event, ...]) -> Write:
    if not events:
        raise recovery()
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
    return Write(before, Checkpoint(index, digest, state), tuple(rows))


def commit(transaction: AbstractContextManager[sqlite3.Connection], change: Write):
    with transaction as db:
        change.persist(db)


def record(
    transaction: AbstractContextManager[sqlite3.Connection],
    job: Job,
    name: str,
    before: Checkpoint,
    events: tuple[Event, ...],
) -> Checkpoint:
    if not events:
        return before
    change = stage(job, name, before, events)
    commit(transaction, change)
    return change.after


def commit_pending(
    transaction: AbstractContextManager[sqlite3.Connection],
    job: Job,
    name: str,
    before: Checkpoint,
    clock: Clock,
) -> Checkpoint:
    picks = before.history.pending
    decisions = tuple(
        observe(job.plan, pick, i, clock) for i, pick in enumerate(picks, before.history.count + 1)
    )
    return record(transaction, job, name, before, decisions)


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
        with db:
            yield db
    finally:
        db.close()


class Writer:
    """One WAL writer. Only DML and its commit hold the database handle."""

    def __init__(self, path: str):
        self.db = _open(path)
        self.owner = Lock()

    @contextmanager
    def transaction(self):
        with self.owner, self.db:
            yield self.db

    def close(self):
        self.db.close()
