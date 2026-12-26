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


@dataclass(frozen=True, slots=True)
class StopScope:
    cause: str
    members: tuple[str, ...]
    seal: str

    @classmethod
    def parse(cls, key: str, request: dict, result: dict) -> StopScope:
        try:
            rows = result["decisions"]
            members = tuple(row["run"] for row in rows)
            retained(request["action"] == result["action"] == "stop")
            retained(request["id"] == result["id"] == key)
            retained(request["run"] == result["run"] in members)
            retained(all(isinstance(run, str) for run in members) and len(set(members)) == len(members))
            retained(all(d["goal"] == "stop" and d["active"] is False for d in rows))
        except (KeyError, TypeError):
            raise Failure("recovery_required", stage="campaign_journal") from None
        return cls(key, members, fingerprint([fingerprint(request), fingerprint(result)]))

    def entries(self):
        return [(run, self.cause, self.seal) for run in self.members]

    def index(self, db: sqlite3.Connection):
        db.executemany("insert into stop_members(run,cause,seal) values(?,?,?)", self.entries())

    def verify(self, db: sqlite3.Connection):
        rows = db.execute("select run,cause,seal from stop_members where cause=?", (self.cause,))
        retained({tuple(row) for row in rows} == set(self.entries()))


def _read(raw: bytes) -> dict:
    try:
        retained(isinstance(raw, bytes))
        value = decode(raw)
        retained(isinstance(value, dict))
        return value
    except Failure:
        raise Failure("recovery_required", stage="campaign_journal") from None


def initialize(db: sqlite3.Connection):
    db.executescript(DDL)
    if db.execute("select 1 from sqlite_master where type='table' and name='stop_members'").fetchone():
        return
    # Reconstruct an earlier journal from the original target snapshots.
    # Make the table and the entire index visible at the same commit.
    with db:
        db.execute("begin")
        db.execute("""create table stop_members(
            seq integer primary key,run text not null references campaigns(run),
            cause text not null references campaign_receipts(id),seal text not null,
            unique(run,cause))""")
        db.execute("create index stop_members_by_cause on stop_members(cause)")
        for key, body, outcome in db.execute(
            "select id,body,outcome from campaign_receipts order by rowid"
        ):
            request = _read(body)
            if request.get("action") == "stop":
                StopScope.parse(key, request, _read(outcome)).index(db)


def receipt(db: sqlite3.Connection, key: str, request: dict) -> dict | None:
    prior = db.execute("select * from campaign_receipts where id=?", (key,)).fetchone()
    if not prior:
        return None
    if prior["body"] != encode(request):
        raise Failure("request_conflict", stage="operator")
    result = _read(prior["outcome"])
    if request["action"] == "stop":
        StopScope.parse(key, request, result).verify(db)
    return result


def save(db: sqlite3.Connection, key: str, body: dict, result: dict):
    db.execute(
        "insert into campaign_receipts values(?,?,?,?)",
        (key, encode(body), encode(result), time.time_ns()),
    )
    if body["action"] == "stop":
        StopScope.parse(key, body, result).index(db)


def stop_groups(db: sqlite3.Connection, file: File) -> dict[str, list[str]]:
    """Project the committed memberships, independently of delivery progress."""
    first = next(
        (
            key
            for key, event in zip(file.causes, file.history, strict=True)
            if event["action"][0] == "stop"
        ),
        None,
    )
    if first is None:
        return {}
    groups: dict[str, list[str]] = {}
    for key, raw, answer in db.execute(
        """select m.cause,r.body,r.outcome from stop_members m
           left join campaign_receipts r on r.id=m.cause where m.run=? order by m.seq""",
        (file.run,),
    ):
        scope = StopScope.parse(key, _read(raw), _read(answer))
        scope.verify(db)
        for target in scope.members:
            groups.setdefault(target, []).append(key)
    retained(first in groups.get(file.run, ()))
    return groups
