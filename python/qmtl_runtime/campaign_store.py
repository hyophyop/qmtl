"""World-owned review history. All writers use the caller's SQLite transaction."""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3
import time

from .campaign_observation import SIGNALS, Observation, event_action
from .recording import fingerprint
from .transport import Failure, decode, encode, fields, identifier, natural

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
create index if not exists reviews_by_cause on reviews(cause);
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
    evidence = _read(row["evidence"])
    head = fingerprint([run, row["subject"], row["custody"], row["digest"], evidence])
    retained(head == row["seal"])
    retained(
        row["slot"] == evidence["binding"]["slot"]
        and row["account"] == evidence["binding"]["account"]
    )
    history = []
    causes = []
    for event in db.execute("select * from reviews where run=? order by revision", (run,)):
        entry = _read(event["event"])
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
    db.execute(
        "insert into reviews values(?,?,?,?,?)", (file.run, version, cause, encode(event), head)
    )
    changed = db.execute(
        "update campaigns set head=?,revision=? where run=? and head=? and revision=?",
        (head, version, file.run, file.head, file.version),
    )
    retained(changed.rowcount == 1)


@dataclass(frozen=True, slots=True)
class Notice:
    key: str
    target: str | None

    @classmethod
    def read(cls, body: dict) -> Notice:
        target = identifier(body["target"]) if "target" in body else None
        return cls(identifier(body["notice"]), target)


def instruction(actor: str, body: dict) -> list:
    action = identifier(body.get("action"))
    expected = {"op", "action", "id", "run", "revision", "proof"}
    if action == "tick":
        fields(body, expected | {"cut", "scope", *SIGNALS})
        return [action, actor, Observation.read(body)]
    if action == "approve":
        fields(body, expected | {"account", "maximum", "expires"})
        return [
            action,
            actor,
            identifier(body["account"]),
            natural(body["maximum"]),
            natural(body["expires"]),
        ]
    if action in ("activate", "recheck"):
        fields(body, expected)
        return [action, actor]
    if action == "stop":
        fields(body, expected | {"scope"})
        if body["scope"] not in ("strategy", "account", "world"):
            raise Failure("invalid_scope", stage="review")
        return [action, actor, body["scope"]]
    if action == "notice":
        fields(body, expected | {"notice"}, {"target"})
        return [action, actor, Notice.read(body)]
    raise Failure("unsupported_operation", stage="review")


@dataclass(frozen=True, slots=True)
class Operation:
    """A receipt can cover several runs, including ones already stopped."""

    cause: str
    target: str
    proof: str
    revision: int
    choice: tuple
    members: tuple[str, ...]
    seal: str

    @property
    def action(self) -> str:
        return self.choice[0]

    @classmethod
    def parse(cls, key: str, request: dict, result: dict) -> Operation:
        try:
            choice = tuple(instruction("operator", request))
            retained(request["op"] == "review")
            target = identifier(request["run"])
            proof = identifier(request["proof"])
            revision = natural(request["revision"])
            action = choice[0]
            rows = result["decisions"]
            members = tuple(row["run"] for row in rows)
            retained(action == result["action"] and result["actor"] == "operator")
            retained(request["id"] == result["id"] == key and result["trade"] is False)
            retained(request["run"] == result["run"] in members)
            retained(
                all(isinstance(run, str) for run in members) and len(set(members)) == len(members)
            )
            if action == "stop":
                retained(all(d["goal"] == "stop" and d["active"] is False for d in rows))
            else:
                retained(action in ("approve", "activate", "recheck", "notice", "tick") and len(rows) == 1)
            retained(result["pending"] == [d["run"] for d in rows if d["unacknowledged"]])
        except (KeyError, TypeError, Failure):
            raise Failure("recovery_required", stage="campaign_journal") from None
        seal = fingerprint([fingerprint(request), fingerprint(result)])
        return cls(key, target, proof, revision, choice, members, seal)

    def entries(self):
        return [(run, self.cause, self.seal) for run in self.members]

    def index(self, db: sqlite3.Connection, targets: bool, stops: bool):
        if targets:
            db.executemany("insert into operator_targets values(?,?,?)", self.entries())
        if stops and self.action == "stop":
            db.executemany("insert into stop_members(run,cause,seal) values(?,?,?)", self.entries())

    def verify(self, db: sqlite3.Connection):
        expected = set(self.entries())
        rows = db.execute(
            "select run,cause,seal from operator_targets where cause=?", (self.cause,)
        )
        retained({tuple(row) for row in rows} == expected)
        if self.action == "stop":
            rows = db.execute(
                "select run,cause,seal from stop_members where cause=?", (self.cause,)
            )
            retained({tuple(row) for row in rows} == expected)

    def check_transition(self, file: File, decision: dict):
        # A repeated stop still points to the first withdrawal. A late fill
        # belongs to that stopped order and creates no authority transition.
        stop = self.action in ("stop", "notice")
        version = decision.get("target_version" if stop else "revision")
        retained(type(version) is int and 2 <= version <= file.version)
        retained(decision.get("account") == file.account and decision.get("slot") == file.slot)
        event = file.history[version - 2]
        changed = file.causes[version - 2] == self.cause
        if changed:
            retained(event["action"] == event_action(file, decision, self.choice))
            retained(event["proof"] == file.proof)
            retained(decision.get("revision") == version)
        else:
            retained(stop and event["action"][0] == "stop")
        if file.run == self.target:
            retained(
                self.proof == file.proof
                and decision.get("revision") == self.revision + int(changed)
            )
        if self.action == "approve":
            retained((decision.get("maximum"), decision.get("expires")) == self.choice[3:])


def _read(raw: bytes) -> dict:
    try:
        retained(isinstance(raw, bytes))
        value = decode(raw)
        retained(isinstance(value, dict))
        return value
    except Failure:
        raise Failure("recovery_required", stage="campaign_journal") from None


def initialize(db: sqlite3.Connection, *, create_index: bool):
    # Keep DDL, validated target snapshots and the journal version in the caller's
    # transaction. executescript would implicitly commit the version first.
    for statement in DDL.strip().rstrip(";").split(";"):
        db.execute(statement)
    tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    targets, stops = "operator_targets" not in tables, "stop_members" not in tables
    retained(not targets or create_index)
    if not (targets or stops):
        return
    if stops:
        db.execute("""create table stop_members(
            seq integer primary key,run text not null references campaigns(run),
            cause text not null references campaign_receipts(id),seal text not null,
            unique(run,cause))""")
        db.execute("create index stop_members_by_cause on stop_members(cause)")
    if targets:
        db.execute("""create table operator_targets(
            run text not null references campaigns(run),
            cause text not null references campaign_receipts(id),seal text not null,
            primary key(cause,run))""")
        db.execute("create index operator_targets_by_run on operator_targets(run)")
    for key, body, outcome in db.execute(
        "select id,body,outcome from campaign_receipts order by rowid"
    ):
        operation = Operation.parse(key, _read(body), _read(outcome))
        operation.index(db, targets, stops)
        operation.verify(db)
    for (run,) in db.execute("select run from campaigns"):
        stop_groups(db, require(db, run))


def receipt(db: sqlite3.Connection, key: str, request: dict) -> dict | None:
    prior = db.execute("select body,outcome from campaign_receipts where id=?", (key,)).fetchone()
    if not prior:
        # Loss of the original bytes is never permission to reassign an ID.
        retained(
            not db.execute(
                """select 1 from operator_targets where cause=?
            union all select 1 from stop_members where cause=?
            union all select 1 from reviews where cause=? limit 1""",
                (key, key, key),
            ).fetchone()
        )
        return None
    result = _read(prior["outcome"])
    operation = Operation.parse(key, _read(prior["body"]), result)
    operation.verify(db)
    for decision in result["decisions"]:
        operation.check_transition(require(db, decision["run"]), decision)
    if prior["body"] != encode(request):
        raise Failure("request_conflict", stage="operator")
    return result


def save(db: sqlite3.Connection, key: str, body: dict, result: dict):
    operation = Operation.parse(key, body, result)
    saved = db.execute(
        "insert into campaign_receipts values(?,?,?,?)",
        (key, encode(body), encode(result), time.time_ns()),
    )
    retained(saved.rowcount == 1)
    operation.index(db, True, True)
    retained(receipt(db, key, body) == result)


def stop_groups(db: sqlite3.Connection, file: File) -> dict[str, list[str]]:
    """Verify this run's operator history, then project all its stop requests."""
    needed = {
        key
        for key, event in zip(file.causes, file.history, strict=True)
        if event["action"][0] not in ("apply", "reconcile")
    }
    groups: dict[str, list[str]] = {}
    for key, raw, answer in db.execute(
        """select t.cause,r.body,r.outcome from operator_targets t
           left join campaign_receipts r on r.id=t.cause where t.run=? order by r.rowid""",
        (file.run,),
    ):
        result = _read(answer)
        operation = Operation.parse(key, _read(raw), result)
        operation.verify(db)
        operation.check_transition(file, result["decisions"][operation.members.index(file.run)])
        needed.discard(key)
        if operation.action == "stop":
            for target in operation.members:
                groups.setdefault(target, []).append(key)
    retained(not needed)
    stops = {r[0] for r in db.execute("select cause from stop_members where run=?", (file.run,))}
    retained(stops == set(groups.get(file.run, ())))
    return groups
