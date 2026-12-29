"""Single-writer recording authority. A journal never opens an exchange connection.

Each owned database has a configured fault domain. A sender can use a process
journal on its host or submit to the independent authority in the host-loss
trial. Only a new transaction can return bytes to the recording transport.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import NamedTuple

from .artifact import artifact
from .dispatch_gate import Current, Prepared, Refusal
from .dispatch_path import Attempt, Issued
from .kernel import Kernel, Reply
from .recording import fingerprint
from .transport import LIMIT, Failure, decode, encode, identifier


class Authority(Enum):
    # Scope and synchronization are one choice. An independent witness
    # has no option to trade durability for caller-side timing.
    SENDER = "full"
    PROCESS_WAL = "process_wal"
    INDEPENDENT = "host"

    @property
    def coverage(self) -> str:
        return "host" if self is Authority.INDEPENDENT else "process"

    @property
    def synchronous(self) -> int:
        return 1 if self is Authority.PROCESS_WAL else 2


@dataclass(frozen=True, slots=True)
class Applied:
    frame: dict
    duplicate: bool
    outbound: bytes | None


@dataclass(frozen=True, slots=True)
class Prefix:
    keys: tuple[str, ...]
    events: tuple[dict, ...]
    frames: tuple[dict, ...]
    digest: str
    issued: tuple[Issued, ...] = ()


def recoverable(frame: dict) -> dict:
    """A compact reconciliation view. This function cannot grant a send."""
    pending = [o for o in frame["orders"] if o["pending"] is not None]
    disputed = frame.get("resources", {}).get("disputed")
    return {
        "action": "reconcile" if frame["mixed"] or pending or disputed else "inspect",
        "pending": pending,
        "epoch": frame["epoch"],
        "version": frame["version"],
        "available": frame["available"],
        "reserved": frame["reserved"],
        "used": frame["used"],
        "mixed": frame["mixed"],
        **({"resources": frame["resources"]} if "resources" in frame else {}),
    }


def command_record(frame: dict) -> dict | None:
    if frame["result"] != "consumed":
        return None
    command = frame["command"]
    order = next(o for o in frame["orders"] if o["id"] == command["order"])
    return {
        "command": command,
        "digest": fingerprint([command, order["scope"], frame["epoch"]]),
        "order": order,
        "epoch": frame["epoch"],
        "reserved": frame["reserved"],
        "consumed": True,
    }


def require(condition: bool):
    if not condition:
        raise Failure("recovery_required", stage="dispatch")


def evidence_for(event: dict, location: Authority) -> dict:
    """Recovery scope is a property of the authority, never of caller data."""
    if not isinstance(event, dict):
        raise Failure("invalid_input")
    if "cut" not in event:
        return event
    cut = event["cut"]
    if not isinstance(cut, dict) or "recorded" in cut:
        raise Failure("invalid_input")
    return {**event, "cut": {**cut, "recorded": location.coverage}}


def chain(digest: str, key: str, event: dict, frame: dict, attempt: Attempt | None = None):
    parts = [digest, key, event, frame]
    if attempt is not None:
        parts.append(attempt.wire())
    return fingerprint(parts)


def recorded_dispatch(command: dict | None, attempt: Attempt | None) -> bytes:
    if attempt is None:
        return encode(command)
    require(command is not None and command["command"]["id"] == attempt.command)
    return encode(dict(consumption=command, path=attempt.wire()))


def recorded_path(body: bytes, command: dict | None) -> Attempt | None:
    if body == encode(command):
        return None
    require(command is not None and isinstance(body, bytes))
    try:
        path = Attempt.parse(decode(body)["path"])
    except (Failure, TypeError, KeyError) as exc:
        raise Failure("recovery_required", stage="dispatch") from exc
    require(body == recorded_dispatch(command, path))
    return path


class Entry(NamedTuple):
    position: int
    key: str
    body: bytes
    response: bytes
    digest: str
    dispatch: bytes


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Exact persisted bytes, never an object returned to a caller."""

    tail: str
    rows: tuple[Entry, ...]

    def existing(self, key: str, body: bytes) -> Applied | None:
        for row in self.rows:
            if row.key == key:
                if row.body != body:
                    raise Failure("request_conflict", stage="dispatch")
                return Applied(decode(row.response), True, None)
        return None

    def events(self) -> tuple[dict, ...]:
        require(all(isinstance(row.body, bytes) for row in self.rows))
        try:
            return tuple(decode(row.body) for row in self.rows)
        except Failure:
            raise Failure("recovery_required", stage="dispatch") from None

    def checked(self, origin: str, events: tuple[dict, ...], frames: tuple[dict, ...]) -> Prefix:
        require(len(frames) == len(self.rows))
        previous = origin
        issued = []
        for i, (row, event, frame) in enumerate(zip(self.rows, events, frames, strict=True), 1):
            command = command_record(frame)
            attempt = recorded_path(row.dispatch, command)
            if attempt is not None:
                issued.append(Issued.restore(row.key, attempt, command))
            previous = chain(previous, row.key, event, frame, attempt)
            require(row.position == i and row.digest == previous)
            require(row.body == encode(event) and row.response == encode(frame))
        require(self.tail == previous)
        return Prefix(tuple(row.key for row in self.rows), events, frames, previous, tuple(issued))


@dataclass(frozen=True, slots=True)
class RecordingInput:
    key: str
    event: dict
    body: bytes
    path: Attempt | None = None

    @classmethod
    def parse(cls, pair: tuple[str, dict], location: Authority) -> RecordingInput:
        if not isinstance(pair, tuple) or len(pair) != 2:
            raise Failure("invalid_input")
        key = identifier(pair[0])
        event = evidence_for(decode(encode(pair[1])), location)
        return cls(key, event, encode(event))


def ready_prefix(
    first: RecordingInput,
    offered: tuple[tuple[str, dict], ...],
    prior: Snapshot,
    location: Authority,
) -> tuple[RecordingInput, ...]:
    """Only contiguous, unconfirmed steps of one recording decision may share a commit."""
    prefix = (first,)
    for item in offered[1:3]:
        kind = prefix[-1].event.get("type")
        if kind not in ("quote", "reserve"):
            break
        if not isinstance(item, tuple) or len(item) != 2 or not isinstance(item[1], dict):
            break
        next_kind = item[1].get("type")
        if next_kind != "send" and not (kind == "quote" and next_kind == "reserve"):
            break
        key = identifier(item[0])
        if any(entry.key == key for entry in prefix) or any(row.key == key for row in prior.rows):
            break
        prefix += (RecordingInput.parse(item, location),)
    return prefix


# The reply envelope is the same for any number of replayed frames.
EMPTY_REPLY_SIZE = len(encode({"ok": True, "value": []})) + 1


@dataclass(frozen=True, slots=True)
class Checkpoint:
    snapshot: Snapshot
    request_bytes: int
    response_bytes: int

    def next_request_size(self, inputs: tuple[RecordingInput, ...]) -> int:
        # Each appended row needs a comma unless the journal is empty.
        commas = len(inputs) - int(not self.snapshot.rows)
        size = self.request_bytes + sum(len(item.body) for item in inputs) + commas
        if size > LIMIT:
            raise Failure("message_limit")
        return size

    def extend(
        self, inputs: tuple[RecordingInput, ...], request_bytes: int, reply: Reply
    ) -> tuple[Checkpoint, tuple[Applied, ...]]:
        require(isinstance(reply.value, list) and len(reply.value) == len(inputs))
        previous = self.snapshot
        count = len(previous.rows)
        length = self.response_bytes + reply.response_bytes - EMPTY_REPLY_SIZE + bool(count)
        entries = []
        applied = []
        digest = previous.tail
        for item, frame in zip(inputs, reply.value, strict=True):
            dispatch = command_record(frame)
            if dispatch is not None:
                require(item.event.get("type") == "send" and len(entries) + 1 == len(inputs))
            attempt = item.path if dispatch is not None else None
            digest = chain(digest, item.key, item.event, frame, attempt)
            entry = Entry(
                count + len(entries) + 1,
                item.key,
                item.body,
                encode(frame),
                digest,
                recorded_dispatch(dispatch, attempt),
            )
            entries.append(entry)
            payload = None
            if dispatch is not None:
                payload = entry.dispatch if attempt is None else encode(dispatch)
            applied.append(Applied(frame, False, payload))
        current = Snapshot(digest, previous.rows + tuple(entries))
        return Checkpoint(current, request_bytes, length), tuple(applied)


@dataclass(frozen=True, slots=True)
class Replayed(Checkpoint):
    """A complete kernel replay matched every immutable row, including dispatches."""

    issued: tuple[Issued, ...]

    def view(self) -> Prefix:
        rows = self.snapshot.rows
        # Callers own the decoded containers. Never cache a mutable Prefix.
        return Prefix(
            tuple(row.key for row in rows),
            self.snapshot.events(),
            tuple(decode(row.response) for row in rows),
            self.snapshot.tail,
            self.issued,
        )


class Journal:
    """Finite replay, checked against every committed prefix before extension."""

    def __init__(
        self,
        path: Path,
        kernel_path: Path,
        config: dict,
        *,
        create: bool = False,
        location: Authority = Authority.SENDER,
    ):
        self._config_body = encode(config)
        self._config = decode(self._config_body)
        require(isinstance(location, Authority))
        self._location = location
        self._origin = fingerprint([2, self._config, location.value, artifact(kernel_path)])
        if create:
            # Never replace an absent recovery authority on a resume attempt.
            path.touch(mode=0o600, exist_ok=False)
        if not path.is_file():
            raise Failure("missing_journal", stage="dispatch")
        self._db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=rw", uri=True, timeout=2)
        try:
            require(self._db.execute("pragma journal_mode=wal").fetchone() == ("wal",))
            self._db.execute(f"pragma synchronous={location.synchronous}")
            require(self._db.execute("pragma synchronous").fetchone() == (location.synchronous,))
            self._db.execute("pragma fullfsync=on")
            self._kernel = Kernel(kernel_path, journal=True)
            self._checkpoint: Checkpoint | None = None
            try:
                if create:
                    self._initialize()
                else:
                    self.read()
            except BaseException:
                self._kernel.close()
                raise
        except BaseException:
            self._db.close()
            raise

    def _initialize(self):
        with self._transaction(write=True) as db:
            checkpoint, _ = self._restore(Snapshot(self._origin, ()))
            db.execute("""create table metadata(
                id integer primary key check(id=1), origin text not null,
                n integer not null, tail text not null, config blob not null)""")
            db.execute(
                "insert into metadata values(1,?,0,?,?)",
                (self._origin, self._origin, self._config_body),
            )
            db.execute("""create table entries(
                n integer primary key, request text not null unique,
                body blob not null, frame blob not null, digest text not null, dispatch blob not null)""")
            require(self._snapshot(db) == checkpoint.snapshot)
        self._checkpoint = checkpoint

    @contextmanager
    def _transaction(self, *, write: bool):
        try:
            with self._db:
                self._db.execute("begin immediate" if write else "begin")
                yield self._db
        except sqlite3.Error as exc:
            raise Failure("recovery_required", stage="dispatch") from exc

    def _snapshot(self, db) -> Snapshot:
        header = db.execute("select origin,n,tail,config from metadata where id=1").fetchone()
        require(header is not None)
        origin, count, tail, body = header
        require(origin == self._origin and body == self._config_body)
        entries = db.execute("select n,request,body,frame,digest,dispatch from entries order by n")
        rows = tuple(map(Entry._make, entries))
        require(count == len(rows))
        return Snapshot(tail, rows)

    def _restore(self, snapshot: Snapshot) -> tuple[Replayed, Prefix]:
        self._checkpoint = None
        events = snapshot.events()
        reply = self._kernel.exchange("accountReplay", config=self._config, events=events)
        prefix = snapshot.checked(self._origin, events, tuple(reply.value))
        return Replayed(snapshot, reply.request_bytes, reply.response_bytes, prefix.issued), prefix

    def _matching(self, snapshot: Snapshot) -> Checkpoint | None:
        current = self._checkpoint
        if current and current.snapshot == snapshot and self._kernel.alive():
            return current
        return None

    def read(self) -> Prefix:
        with self._transaction(write=False) as db:
            snapshot = self._snapshot(db)
            current = self._matching(snapshot)
            if isinstance(current, Replayed):
                return current.view()
            checkpoint, prefix = self._restore(snapshot)
        self._checkpoint = checkpoint
        return prefix

    def _resume(self, db) -> Checkpoint:
        snapshot = self._snapshot(db)
        current = self._matching(snapshot)
        if current:
            return current
        checked, _ = self._restore(snapshot)
        self._checkpoint = checked
        return checked

    def _advance(
        self, checked: Checkpoint, inputs: tuple[RecordingInput, ...]
    ) -> tuple[Checkpoint, tuple[Applied, ...]]:
        previous = checked.snapshot
        size = checked.next_request_size(inputs)
        # No continuation until commit. A failed calculation, insert or
        # commit forces full verification before another request can issue.
        self._checkpoint = None
        params = (
            {"event": inputs[0].event}
            if len(inputs) == 1
            else {"events": [item.event for item in inputs]}
        )
        reply = self._kernel.exchange("accountReplay", after=len(previous.rows), **params)
        updated, results = checked.extend(inputs, size, reply)
        if updated.response_bytes > LIMIT:
            # Preserve the full replay's framing error and pipe lifecycle.
            self._kernel("accountReplay", config=self._config, events=updated.snapshot.events())
            raise Failure("message_limit")
        return updated, results

    def apply(self, key: str, event: dict, *, attempt: Attempt | None = None) -> Applied:
        return self.apply_ready(((key, event),), attempt=attempt)[0]

    def apply_ready(
        self, offered: tuple[tuple[str, dict], ...], *, attempt: Attempt | None = None
    ) -> tuple[Applied, ...]:
        """Commit a nonempty prefix of immediately available replayable inputs.

        Advance the source by the returned length only. Never offer events
        that depend on a reply until that reply has actually been received.
        A physical attempt is valid only for the final send in this prefix.
        On replay a changed physical route never changes a prior logical result.
        """
        if not isinstance(offered, tuple) or not offered:
            raise Failure("invalid_input")
        first = RecordingInput.parse(offered[0], self._location)
        with self._transaction(write=True) as db:
            previous = self._resume(db)
            duplicate = previous.snapshot.existing(first.key, first.body)
            if duplicate is not None:
                return (duplicate,)
            inputs = ready_prefix(first, offered, previous.snapshot, self._location)
            if attempt is not None:
                if not isinstance(attempt, Attempt) or len(inputs) != len(offered):
                    raise Failure("invalid_input", stage="dispatch")
                attempt.check(inputs[-1].event)
                inputs = (*inputs[:-1], replace(inputs[-1], path=attempt))
            updated, results = self._persist(db, previous, inputs)
        self._checkpoint = updated
        return results

    def _persist(
        self, db: sqlite3.Connection, previous: Checkpoint, inputs: tuple[RecordingInput, ...]
    ) -> tuple[Checkpoint, tuple[Applied, ...]]:
        updated, results = self._advance(previous, inputs)
        entries = updated.snapshot.rows[len(previous.snapshot.rows) :]
        db.executemany("insert into entries values(?,?,?,?,?,?)", entries)
        db.execute(
            "update metadata set n=?,tail=? where id=1",
            (entries[-1].position, updated.snapshot.tail),
        )
        # A successful statement may still have skipped or changed a row.
        require(self._snapshot(db) == updated.snapshot)
        return updated, results

    def issue(self, prepared: Prepared, observe: Callable[[], Current]) -> Applied | Refusal:
        """Check a synchronous slot owner at the account's serialization point.

        A retry identifies the original *proposal*. Time and route were picked
        by the owner, so neither can turn that receipt into a new dispatch.
        """
        if not isinstance(prepared, Prepared):
            raise Failure("invalid_input", stage="dispatch")
        intent = prepared.intent
        with self._transaction(write=True) as db:
            previous = self._resume(db)
            for row in previous.snapshot.rows:
                if row.key == intent.key:
                    prior = decode(row.body)
                    event = evidence_for(intent.event(prior["at"]), self._location)
                    if encode(event) != row.body:
                        raise Failure("request_conflict", stage="dispatch")
                    return Applied(decode(row.response), True, None)
            current = observe()
            if not isinstance(current, Current):
                raise Failure("invalid_input", stage="dispatch")
            if (refused := current.refusal(prepared)) is not None:
                return refused
            event = evidence_for(intent.event(current.now_us), self._location)
            item = RecordingInput(intent.key, event, encode(event), prepared.attempt)
            updated, (result,) = self._persist(db, previous, (item,))
        self._checkpoint = updated
        return result

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            self._kernel.close()
        finally:
            self._db.close()
