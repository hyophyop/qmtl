"""Gateway journal: immutable receipts, live progress, current authorization."""

from __future__ import annotations

import secrets
import sqlite3
import time

from .config import COMPONENTS, Settings, validate_peer
from .kernel import Kernel
from .runs import held
from . import forecast, recording
from .transport import Failure, decode, encode, fields, identifier

DDL = """
create table if not exists receipts (
 subject text, request_id text, run text unique, identity blob not null, dag blob not null,
 primary key(subject,request_id)
);
create table if not exists acceptance (
 run text primary key references receipts(run),artifact text not null, accepted_ns integer not null,durable_ns integer
);
create table if not exists research_reports(
 run text primary key references acceptance(run), digest text not null
);
create table if not exists simulation_owner(
 run text primary key references acceptance(run), custody text not null
);
"""


def capability_report(owner: str, present: dict[str, bool]) -> dict:
    evidence = {
        "gateway": "receipt_journal",
        "world": "policy_journal",
        "dag": "pinned_run_journal",
        "events": "sqlite_wal_full",
        "questdb": "questdb_wal_query",
    }
    return {
        role: {
            "owner": owner,
            "reachable": present[role],
            "evidence": evidence[role],
            "reads": present[role],
            "publication": role in {"events", "questdb"} and present[role],
            "recovery": "retained_directory" if present[role] else "unverified",
            "host_loss": False,
        }
        for role in COMPONENTS
    }


class Gateway:
    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel):
        self.settings = settings
        self.db = db
        self.kernel = kernel
        self.pause: str | None = None
        self.dag = settings.channel("dag")
        self.world = settings.channel("world")
        db.executescript(DDL)

    def _admit(self, subject: str, world: str, action: str) -> dict:
        return self.world.call({"op": "admit", "subject": subject, "world": world, "action": action})

    def _ready(self, subject: str) -> dict:
        identity = self.settings.identity()
        health = {"gateway": True, "world": False, "dag": False, "events": False, "questdb": False}
        status = {"events": False, "storage": False, "positions": []}
        reason = None
        for name, channel in (("world", self.world), ("dag", self.dag)):
            try:
                validate_peer(channel, name, self.settings.mode)
                health[name] = True
            except Failure as error:
                if error.code in ("unauthorized", "configuration_mismatch"):
                    raise
                reason = error.code
        services = health["world"] and health["dag"]
        if services:
            try:
                self._admit(subject, "research", "lookup")
                status = self.dag.call({"op": "status", "subject": subject})
                health.update(events=status["events"], questdb=status["storage"])
            except Failure as error:
                if error.code in ("read_revoked", "unauthorized", "configuration_mismatch"):
                    raise
                services = False
                reason = error.code

        def readiness(pub: int, h: int | None) -> dict:
            return self.kernel(
                "ready",
                services=services,
                events=status["events"],
                storage=status["storage"],
                published=pub,
                contiguous=h or 0,
            )

        positions = status["positions"]
        actions = (
            readiness(positions[0]["published"], positions[0]["contiguous"])
            if len(positions) == 1
            else readiness(0, 0)
        )
        return {
            **identity,
            "alive": True,
            "actions": actions,
            "service_error": reason,
            "capabilities": capability_report(identity["owner"], health),
            "streams": [
                {**pos, "actions": readiness(pos["published"], pos["contiguous"])} for pos in positions
            ],
            "supported": [
                "market@1",
                "publish@1",
                "tag_query@1",
                "observe@1",
                "subtract_ticks@1",
                "mean@1",
                "questdb@1",
            ],
            "forecast": {
                "world": "research",
                "trade": False,
                "max_quotes": 256,
                "horizon_ms": 50,
                "method": "bidRise@1",
                "rule": "threshold@1",
                "available": services,
            },
            "campaign": {
                "policy": "institutional@1",
                "world": "paper",
                "market": "X",
                "order_effect": "recording",
                "requires_review": True,
                "latency": "exploratory",
                "automatic_promotion": False,
                "max_events": 64,
                "warmup": 60,
                "available": services,
                "trade": False,
            },
            "recording": {
                "world": "paper",
                "trading": False,
                "placements": ["local", "worker"],
                "latency": ["exploratory"],
                "stages": ["accepted", "committed", "propagated", "reconciled"],
                "available": services,
            },
            "world": "research",
            "domain": "research_data",
            "trading": False,
        }

    def _lookup(self, subject: str, request: dict) -> sqlite3.Row:
        if "request_id" in request:
            fields(request, {"op", "request_id"})
            row = self.db.execute(
                "select * from receipts where subject=? and request_id=?",
                (subject, identifier(request["request_id"])),
            ).fetchone()
        else:
            fields(request, {"op", "run"})
            row = self.db.execute(
                "select * from receipts where subject=? and run=?",
                (subject, identifier(request["run"])),
            ).fetchone()
        if row is None:
            raise Failure("not_found", stage="receipt")
        return row

    def _accept(self, subject: str, request: dict) -> sqlite3.Row:
        fields(request, {"op", "request_id", "world", "dag"})
        req = identifier(request["request_id"])
        world = identifier(request["world"])
        study = forecast.supports(request["dag"])
        paper = not study and (world == "paper" or recording.paper_body(request["dag"]))
        if study:
            plan = forecast.prepare(self.kernel, request["dag"])
        elif paper:
            body = recording.parse(request["dag"], self.kernel)
            plan = body.plan()
        else:
            plan = self.kernel("plan", dag=request["dag"])
        identity = encode({"world": world, "action": plan["kind"], "plan": plan})
        row = self.db.execute(
            "select * from receipts where subject=? and request_id=?", (subject, req)
        ).fetchone()
        if row:
            if row["identity"] != identity:
                raise Failure("request_conflict", stage="receipt")
            return row
        self._admit(subject, world, plan["kind"])
        if paper:
            if isinstance(body, recording.Trial):
                recording.eligibility(body, self.settings.artifact)
            elif isinstance(body, recording.Withdrawal):
                target = self._lookup(subject, {"op": "lookup", "run": body.target})
                if decode(target["identity"])["action"] != "simulate":
                    raise Failure("wrong_scope", stage="activation")
        else:
            ready = self._ready(subject)
            permission = ready["actions"][plan["kind"]]
            if permission not in ("ready", "waiting_history"):
                raise Failure(permission, stage="readiness")
        run = secrets.token_hex(16)
        accepted = time.time_ns()
        with self.db:
            self.db.execute(
                "insert into receipts values(?,?,?,?,?)",
                (subject, req, run, identity, encode(request["dag"])),
            )
            self.db.execute(
                "insert into acceptance values(?,?,?,null)", (run, self.settings.artifact, accepted)
            )
            if paper and plan["kind"] in ("simulate", "campaign"):
                self.db.execute(
                    "insert into simulation_owner values(?,?)", (run, self.settings.custody)
                )
        with self.db:
            self.db.execute("update acceptance set durable_ns=? where run=?", (time.time_ns(), run))
        return self._lookup(subject, {"op": "lookup", "request_id": req})

    def handle(self, subject: str, request: dict, admin: bool) -> dict:
        if admin:
            if request["op"] == "hold_stage":
                self.pause = recording.stage_control(request, gateway=True)
                return {"stage": self.pause}
            raise Failure("forbidden")
        op = request["op"]
        if op == "ready":
            fields(request, {"op"})
            return self._ready(subject)
        if op in ("order", "promote"):
            fields(request, {"op", "world"})
            return self._admit(subject, identifier(request["world"]), op)
        if op not in ("lookup", "submit", "resume", "trace"):
            raise Failure("unsupported_operation")
        self._admit(subject, "research", "lookup")
        row = self._accept(subject, request) if op == "submit" else self._lookup(subject, request)
        identity = decode(row["identity"])
        grant = self._admit(
            subject, identity["world"], "lookup" if op in ("lookup", "trace") else identity["action"]
        )
        paper = identity["world"] == "paper"
        proof = self.db.execute("select * from acceptance where run=?", (row["run"],)).fetchone()
        study = identity["action"] in forecast.ACTIONS
        if (paper or study) and not proof:
            raise Failure("recovery_required", stage="receipt")
        receipt = {
            "accepted": True,
            "project": self.settings.project,
            "request_id": row["request_id"],
            "run": row["run"],
            **identity,
            "graph": recording.graph(identity["plan"]),
            **({"artifact": proof["artifact"]} if paper or study else {}),
        }
        query = {"run": row["run"], "subject": subject, "world": identity["world"]}
        try:
            if study:
                operation = (
                    op
                    if op in ("trace", "lookup")
                    else ("lookup" if self.pause == "accepted" else "run")
                )
                progress = forecast.recover_or_run(
                    self.db,
                    self.dag,
                    dict(
                        **query,
                        plan=identity["plan"],
                        artifact=proof["artifact"],
                        dag=decode(row["dag"]),
                    ),
                    operation=operation,
                )
            elif paper:
                owner_matches = (
                    identity["action"] not in ("simulate", "campaign")
                    or self.db.execute(
                        "select 1 from simulation_owner where run=? and custody=?",
                        (row["run"], self.settings.custody),
                    ).fetchone()
                    is not None
                )
                # An immutable receipt can cross a custody transfer. Even if
                # interrupted before commitment it never becomes a new grant.
                campaign = identity["action"] == "campaign"
                # Under transferred custody only a pre-existing campaign can
                # acknowledge reductions. New activations remain fenced.
                inspect = op in ("lookup", "trace") or (not owner_matches and not campaign)
                if self.pause == "accepted" and not inspect:
                    inspect = True
                progress = self.dag.call(
                    {
                        "op": "campaign" if campaign else "paper",
                        **(
                            {"accepted_ns": proof["accepted_ns"], "original_owner": owner_matches}
                            if campaign
                            else {}
                        ),
                        "operation": "lookup" if inspect else "run",
                        **query,
                        "plan": identity["plan"],
                        "artifact": proof["artifact"],
                        **({} if inspect else {"dag": decode(row["dag"])}),
                    }
                )
                if not owner_matches and not campaign:
                    progress = recording.prior_owner(progress)
            elif op in ("lookup", "trace"):
                progress = self.dag.call({"op": "trace" if op == "trace" else "result", **query})
            else:
                progress = self.dag.call({"op": "run", **query, "dag": decode(row["dag"])})
        except Failure as error:
            if study:
                if error.code in forecast.UNAUTHORIZED:
                    raise
                progress = forecast.blocked(
                    Failure("outcome_unknown", stage="dag")
                    if error.code in forecast.TRANSIENT
                    else error
                )
            elif paper and error.code not in (
                "connection_failed",
                "outcome_unknown",
                "kernel_unavailable",
                "read_revoked",
                "forbidden",
                "unauthorized",
            ):
                progress = {**recording.accepted(), **held(error), "phase": "accepted"}
            elif op == "trace" or error.code in ("read_revoked", "forbidden", "unauthorized"):
                raise
            else:
                progress = held(Failure("outcome_unknown", stage="dag", context={"reason": error.code}))
                if paper:
                    progress = {**recording.accepted(), **progress, "phase": "accepted"}
        self._admit(subject, identity["world"], "lookup")
        if op == "trace":
            progress.setdefault("trace", {})["request"] = dict(proof) if proof else None
            progress["trace"]["current_artifact"] = self.settings.artifact
        return {"receipt": receipt, "grant": grant, "progress": progress}

    def tick(self) -> None:
        pass
