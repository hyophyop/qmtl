"""WorldService owns the ordered paper activation and withdrawal decisions."""

from __future__ import annotations
import sqlite3
import time

from .recording import PAPER_ACTIONS
from .transport import Failure, fields, identifier

DDL = """
create table if not exists paper_authority(
 subject text not null, request_run text primary key, target text not null, action text not null,
 version integer not null, digest text not null, grant_revision integer not null,
 committed_ns integer not null
);
create table if not exists simulation_decision_owner(
 request_run text primary key references paper_authority(request_run), custody text not null
);
create index if not exists paper_target on paper_authority(subject,target,version);
"""


def action_for(kind: str, requested: str, target: str, prior_kind: str | None) -> int:
    if kind == "withdraw":
        # The Gateway verifies the immutable simulation receipt. A stop
        # can arrive after acceptance but before the first activation commit.
        if prior_kind not in ("simulate", None) or target == requested:
            raise Failure("not_found", stage="activation")
        return 2
    if kind not in PAPER_ACTIONS or requested != target:
        raise Failure("wrong_scope", stage="activation")
    return 1


class Authority:
    def __init__(self, db: sqlite3.Connection, custody: str):
        self.custody = custody
        self.db = db
        db.executescript(DDL)

    def handle(self, request: dict, grant: dict) -> dict:
        commit = request["op"] == "commit_paper"
        fields(request, {"op", "subject", "run", "target"} | ({"kind", "digest"} if commit else set()))
        subject = identifier(request["subject"])
        run = identifier(request["run"])
        target = identifier(request["target"])
        if not grant["read"]:
            raise Failure("read_revoked")
        if commit:
            kind = identifier(request["kind"])
            digest = identifier(request["digest"])
            prior = self.db.execute(
                "select action from paper_authority where subject=? and request_run=? and version=1",
                (subject, target),
            ).fetchone()
            version = action_for(kind, run, target, prior[0] if prior else None)
            with self.db:
                insert = self.db.execute(
                    "insert or ignore into paper_authority values(?,?,?,?,?,?,?,?)",
                    (subject, run, target, kind, version, digest, grant["version"], time.time_ns()),
                )
                if insert.rowcount and kind == "simulate":
                    self.db.execute(
                        "insert into simulation_decision_owner values(?,?)", (run, self.custody)
                    )
        claim = self.db.execute(
            "select * from paper_authority where subject=? and request_run=? and target=?",
            (subject, run, target),
        ).fetchone()
        if commit and (not claim or claim["digest"] != digest or claim["action"] != kind):
            raise Failure("request_conflict", stage="activation")
        current = self.db.execute(
            "select max(version) from paper_authority where subject=? and target=?", (subject, target)
        ).fetchone()[0]
        owner_matches = (
            not claim
            or claim["action"] != "simulate"
            or self.db.execute(
                "select 1 from simulation_decision_owner where request_run=? and custody=?",
                (run, self.custody),
            ).fetchone()
            is not None
        )
        return {
            "same_owner": owner_matches,
            "decision": dict(claim) if claim else None,
            "current": current,
            "allowed": bool(
                owner_matches
                and current == 1
                and claim
                and claim["action"] == "simulate"
                and claim["grant_revision"] == grant["version"]
            ),
            "trading": False,
            "read_version": grant["version"],
        }
