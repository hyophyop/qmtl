"""Single-writer recording authority. A journal never opens an exchange connection.

Each owned database has a configured fault domain. A sender can use a process
journal on its host or submit to the independent authority in the host-loss
trial. Only a new transaction can return bytes to the recording transport.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import sqlite3

from .artifact import artifact
from .kernel import Kernel
from .recording import fingerprint
from .transport import Failure, decode, encode, identifier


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


def recoverable(frame: dict) -> dict:
    """A compact reconciliation view. This function cannot grant a send."""
    pending = [o for o in frame["orders"] if o["pending"] is not None]
    return {
        "action": "reconcile" if frame["mixed"] or pending else "inspect",
        "pending": pending,
        "epoch": frame["epoch"],
        "version": frame["version"],
        "available": frame["available"],
        "reserved": frame["reserved"],
        "used": frame["used"],
        "mixed": frame["mixed"],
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


def chain(digest: str, key: str, event: dict, frame: dict):
    return fingerprint([digest, key, event, frame])


def verified(rows, origin, count, tail, replay) -> Prefix:
    require(count == len(rows))
    events = tuple(decode(row[2]) for row in rows)
    frames = tuple(replay(events))
    require(len(frames) == len(events))
    previous = origin
    for i, (row, event, frame) in enumerate(zip(rows, events, frames, strict=True), 1):
        n, key, body, recorded, digest, payload = row
        previous = chain(previous, key, event, frame)
        require(n == i and body == encode(event) and recorded == encode(frame) and digest == previous)
        require(payload == encode(command_record(frame)))
    require(tail == previous)
    return Prefix(tuple(r[1] for r in rows), events, frames, previous)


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
        self._config = decode(encode(config))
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
            self._kernel = Kernel(kernel_path)
            try:
                if create:
                    self._initialize()
                self.read()
            except BaseException:
                self._kernel.close()
                raise
        except BaseException:
            self._db.close()
            raise

    def _initialize(self):
        with self._transaction(write=True) as db:
            self._replay(())
            db.execute("""create table metadata(
                id integer primary key check(id=1), origin text not null,
                n integer not null, tail text not null, config blob not null)""")
            db.execute(
                "insert into metadata values(1,?,0,?,?)",
                (self._origin, self._origin, encode(self._config)),
            )
            db.execute("""create table entries(
                n integer primary key, request text not null unique,
                body blob not null, frame blob not null, digest text not null, dispatch blob not null)""")

    @contextmanager
    def _transaction(self, *, write: bool):
        try:
            with self._db:
                self._db.execute("begin immediate" if write else "begin")
                yield self._db
        except sqlite3.Error as exc:
            raise Failure("recovery_required", stage="dispatch") from exc

    def _replay(self, events):
        return self._kernel("accountReplay", config=self._config, events=events)

    def _prefix(self, db):
        header = db.execute("select origin,n,tail,config from metadata where id=1").fetchone()
        require(header is not None)
        origin, count, tail, body = header
        require(origin == self._origin and body == encode(self._config))
        return verified(
            db.execute("select * from entries order by n").fetchall(), origin, count, tail, self._replay
        )

    def read(self) -> Prefix:
        with self._transaction(write=False) as db:
            return self._prefix(db)

    def apply(self, key: str, event: dict) -> Applied:
        key = identifier(key)
        effective = evidence_for(decode(encode(event)), self._location)
        with self._transaction(write=True) as db:
            prefix = self._prefix(db)
            if key in prefix.keys:
                n = prefix.keys.index(key)
                if encode(prefix.events[n]) != encode(effective):
                    raise Failure("request_conflict", stage="dispatch")
                return Applied(prefix.frames[n], True, None)
            frames = self._replay([*prefix.events, effective])
            require(tuple(frames[:-1]) == prefix.frames)
            frame = frames[-1]
            n = len(frames)
            digest = chain(prefix.digest, key, effective, frame)
            dispatch = command_record(frame)
            db.execute(
                "insert into entries values(?,?,?,?,?,?)",
                (n, key, encode(effective), encode(frame), digest, encode(dispatch)),
            )
            db.execute("update metadata set n=?,tail=? where id=1", (n, digest))
        # The transaction has consumed the command, including if this process
        # dies between returning and the first byte of the recording write.
        return Applied(frame, False, None if dispatch is None else encode(dispatch))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            self._kernel.close()
        finally:
            self._db.close()
