"""World-owned review history. All writers use the caller's SQLite transaction."""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3
import time

from .recording import fingerprint
from .transport import Failure, decode, encode

DDL = """
create table if not exists campaigns(
 run text primary key,subject text not null,account text not null,slot text not null,
 custody text not null,digest text not null,evidence blob not null,seal text not null,
 revision integer not null,head text not null,worker text not null,checked text not null
);
create table if not exists reviews(
 run text not null references campaigns(run),revision integer not null,
 cause text not null,event blob not null,seal text not null,primary key(run,revision)
);
create table if not exists campaign_receipts(
 id text primary key,body blob not null,outcome blob not null,at_ns integer not null
);
create table if not exists assignments(
 run text primary key references campaigns(run),account text not null,slot text not null,
 enrolled_ns integer not null,posted integer not null,head text not null,unique(account,slot)
);
create table if not exists recording_log(
 seq integer primary key autoincrement,run text not null references assignments(run),n integer not null,
 revision integer not null,kind text not null,record blob not null,at_ns integer not null,
 seal text not null,unique(run,n)
);
"""


@dataclass(frozen=True, slots=True)
class File:
    run: str
    subject: str
    custody: str
    digest: str
    evidence: dict
    history: tuple[dict, ...]
    causes: tuple[str, ...]
    head: str
    worker: str
    checked: str

    @property
    def version(self):
        return len(self.history) + 1

    @property
    def account(self):
        return self.evidence["binding"]["account"]

    @property
    def proof(self):
        return self.evidence["proof"]

    @property
    def slot(self):
        return self.evidence["binding"]["slot"]


def retained(condition):
    if not condition:
        raise Failure("recovery_required", stage="campaign_journal")


def register(
    db: sqlite3.Connection,
    run: str,
    subject: str,
    custody: str,
    digest: str,
    evidence: dict,
    worker: str,
    epoch: str,
):
    binding = evidence["binding"]
    retained(
        binding["run"] == run
        and binding["author"] == subject
        and fingerprint(binding) == evidence["proof"]
    )
    retained(
        binding["assessment"]
        == fingerprint([evidence["report"], evidence["support"], evidence["finding"]])
    )
    seal = fingerprint([run, subject, custody, digest, evidence])
    db.execute(
        "insert into campaigns values(?,?,?,?,?,?,?,?,1,?,?,?)",
        (
            run,
            subject,
            binding["account"],
            binding["slot"],
            custody,
            digest,
            encode(evidence),
            seal,
            seal,
            worker,
            epoch,
        ),
    )


def load(db: sqlite3.Connection, run: str) -> File | None:
    row = db.execute("select * from campaigns where run=?", (run,)).fetchone()
    if not row:
        return None
    evidence = decode(row["evidence"])
    head = fingerprint([run, row["subject"], row["custody"], row["digest"], evidence])
    retained(head == row["seal"])
    retained(
        row["slot"] == evidence["binding"]["slot"] and row["account"] == evidence["binding"]["account"]
    )
    history = []
    causes = []
    for event in db.execute("select * from reviews where run=? order by revision", (run,)):
        entry = decode(event["event"])
        retained(entry["revision"] == len(history) + 1 and event["revision"] == len(history) + 2)
        head = fingerprint([head, event["cause"], entry])
        retained(head == event["seal"])
        history.append(entry)
        causes.append(event["cause"])
    retained(row["revision"] == len(history) + 1 and row["head"] == head)
    return File(
        run,
        row["subject"],
        row["custody"],
        row["digest"],
        evidence,
        tuple(history),
        tuple(causes),
        head,
        row["worker"],
        row["checked"],
    )


def require(db: sqlite3.Connection, run: str) -> File:
    loaded = load(db, run)
    if loaded is None:
        raise Failure("not_found", stage="campaign")
    return loaded


def append(db: sqlite3.Connection, file: File, cause: str, event: dict):
    head = fingerprint([file.head, cause, event])
    version = file.version + 1
    db.execute("insert into reviews values(?,?,?,?,?)", (file.run, version, cause, encode(event), head))
    changed = db.execute(
        "update campaigns set head=?,revision=? where run=? and head=? and revision=?",
        (head, version, file.run, file.head, file.version),
    )
    retained(changed.rowcount == 1)


def receipt(db: sqlite3.Connection, key: str, request: dict) -> dict | None:
    prior = db.execute("select * from campaign_receipts where id=?", (key,)).fetchone()
    if not prior:
        return None
    if prior["body"] != encode(request):
        raise Failure("request_conflict", stage="operator")
    return decode(prior["outcome"])


def save(db: sqlite3.Connection, key: str, body: dict, result: dict):
    db.execute(
        "insert into campaign_receipts values(?,?,?,?)",
        (key, encode(body), encode(result), time.time_ns()),
    )
