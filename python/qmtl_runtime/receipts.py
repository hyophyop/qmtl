"""Gateway-owned immutable acceptance. Publication always follows the commit."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from hashlib import sha256
import sqlite3
import time
from typing import NamedTuple

from .transport import Failure, encode


def incomplete() -> Failure:
    return Failure("recovery_required", stage="receipt")


TABLES = (
    """create table if not exists receipts (
       subject text, request_id text, run text unique, identity blob not null, dag blob not null,
       primary key(subject,request_id))""",
    """create table if not exists acceptance (
       run text primary key references receipts(run), artifact text not null,
       accepted_ns integer not null, durable_ns integer)""",
    """create table if not exists simulation_owner (
       run text primary key references acceptance(run), custody text not null)""",
    """create table if not exists receipt_bindings (
       subject text not null, request_id text not null, run text unique not null references acceptance(run),
       custody text, imported integer not null check(imported in (0,1)), seal text not null,
       primary key(subject,request_id))""",
)

ENTRIES = """select r.subject, r.request_id, r.run, r.identity, r.dag,
                    a.artifact, a.accepted_ns, a.durable_ns, o.custody as owner,
                    b.custody, b.imported, b.seal
             from receipts r
             left join acceptance a on a.run=r.run
             left join simulation_owner o on o.run=r.run
             left join receipt_bindings b on b.subject=r.subject
                  and b.request_id=r.request_id and b.run=r.run"""


class Key(Enum):
    REQUEST = "request_id"
    RUN = "run"


class Binding(NamedTuple):
    subject: str
    request_id: str
    run: str
    custody: str | None
    imported: bool
    seal: str


@dataclass(frozen=True, slots=True)
class Receipt:
    subject: str
    request_id: str
    run: str
    identity: bytes
    dag: bytes
    artifact: str
    accepted_ns: int
    custody: str | None
    durable_ns: int | None = None
    imported: bool = False

    @property
    def proof(self):
        return dict(
            run=self.run,
            artifact=self.artifact,
            accepted_ns=self.accepted_ns,
            durable_ns=self.durable_ns,
        )

    def binding(self, project: str) -> Binding:
        # Both blobs are bounded independently. Do not reframe them as a single request.
        values = [
            project,
            self.subject,
            self.request_id,
            self.run,
            self.artifact,
            self.accepted_ns,
            self.custody,
            self.imported,
            sha256(self.identity).hexdigest(),
            sha256(self.dag).hexdigest(),
        ]
        return Binding(
            self.subject,
            self.request_id,
            self.run,
            self.custody,
            self.imported,
            sha256(encode(values)).hexdigest(),
        )

    @classmethod
    def restore(cls, row, *, migrating: bool = False) -> Receipt:
        if not (
            all(
                isinstance(row[k], str) and row[k] for k in ("subject", "request_id", "run", "artifact")
            )
            and isinstance(row["identity"], bytes)
            and isinstance(row["dag"], bytes)
            and type(row["accepted_ns"]) is int
            and row["accepted_ns"] > 0
            and (migrating or row["imported"] in (0, 1))
            and (row["durable_ns"] is None or type(row["durable_ns"]) is int)
        ):
            raise incomplete()
        return cls(
            row["subject"],
            row["request_id"],
            row["run"],
            row["identity"],
            row["dag"],
            row["artifact"],
            row["accepted_ns"],
            row["owner"] if migrating else row["custody"],
            row["durable_ns"],
            migrating or bool(row["imported"]),
        )


def initialize(db: sqlite3.Connection, project: str, *, migrating: bool) -> None:
    for sql in TABLES:
        db.execute(sql)
    if migrating:
        # Preserve existing fields as read. Bind only entries with an acceptance record.
        # The Gateway checks the original plan before using an imported receipt.
        store = Receipts(db, project)
        for row in db.execute(ENTRIES + " where a.run is not null"):
            original = Receipt.restore(row, migrating=True)
            db.execute("insert into receipt_bindings values(?,?,?,?,?,?)", original.binding(project))
            if store.find(original.subject, Key.RUN, original.run) != original:
                raise incomplete()


class Receipts:
    def __init__(self, db: sqlite3.Connection, project: str):
        self.db = db
        self.project = project

    def find(self, subject: str, by: Key, value: str) -> Receipt | None:
        key = by.value
        args = (subject, value)
        row = self.db.execute(ENTRIES + f" where r.subject=? and r.{key}=?", args).fetchone()
        if row is None:
            # A lost request must not free the key for a second run.
            if self.db.execute(
                f"select 1 from receipt_bindings where subject=? and {key}=?", args
            ).fetchone():
                raise incomplete()
            return None
        saved = Receipt.restore(row)
        if row["seal"] != saved.binding(self.project).seal:
            raise incomplete()
        # Losing a custody grant can only reduce rights. Preserve read and withdrawal.
        return saved if row["owner"] == saved.custody else replace(saved, custody=None)

    def accept(self, entry: Receipt) -> Receipt:
        db = self.db
        try:
            with db:
                db.execute(
                    "insert into receipts values(?,?,?,?,?)",
                    (entry.subject, entry.request_id, entry.run, entry.identity, entry.dag),
                )
                db.execute(
                    "insert into acceptance values(?,?,?,null)",
                    (entry.run, entry.artifact, entry.accepted_ns),
                )
                if entry.custody is not None:
                    db.execute("insert into simulation_owner values(?,?)", (entry.run, entry.custody))
                db.execute(
                    "insert into receipt_bindings values(?,?,?,?,?,?)", entry.binding(self.project)
                )
                if self.find(entry.subject, Key.RUN, entry.run) != entry:
                    raise incomplete()
            # The commit has happened even if its timestamp cannot be measured.
            observed = time.time_ns()
            with db:
                db.execute("update acceptance set durable_ns=? where run=?", (observed, entry.run))
                saved = self.find(entry.subject, Key.RUN, entry.run)
                if saved is None or saved not in (entry, replace(entry, durable_ns=observed)):
                    raise incomplete()
            return saved
        except sqlite3.Error as exc:
            raise incomplete() from exc
