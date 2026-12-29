"""DAG Manager's durable delivery and independent recording replay."""

from __future__ import annotations

from contextlib import nullcontext
import secrets
import sqlite3
import time

from .assessment import evaluate
from .campaign_lifecycle import lifecycle
from .operation_journal import checked_recording
from .config import Settings
from .kernel import Kernel
from .paper import hold
from .recording import Campaign, accepted, fingerprint, parse, placement_plan, prior_owner
from .transport import Failure, REMEDIES, decode, encode, fields, identifier, natural

DDL = """
create table if not exists evaluations(
 run text primary key,digest text not null,seal text not null,evidence blob not null,registered integer not null
);
create table if not exists deliveries(
 run text not null references evaluations(run),version integer not null,proof text not null,
 goal text not null,applied_ns integer not null,primary key(run,version)
);
"""


def verify(condition: bool, stage: str):
    if not condition:
        raise Failure("recovery_required", stage=stage)


def recording_failure(progress: dict, code: str) -> dict:
    """A concurrent stop, change of authority or completion supersedes this attempt."""
    if progress["complete"] or not progress["allowed"]:
        return progress
    return hold(progress, code)


def describe(evidence: dict, world: dict, delivery: dict | None, archive: bool) -> dict:
    decision = world["decision"]
    phase, why = decision["phase"], decision["reason"]
    stage = phase if phase != "held" else "evaluation"
    state = phase
    if why not in (None, "missing_approval"):
        state = why
    if archive and decision["goal"] != "stop":
        state = "authority_changed"
    plan = evidence["plan"]
    run = evidence["binding"]["run"]
    sim = evidence["report"].get("simulation")
    complete = world["complete"]
    if state == "candidate":
        next_step = "The operator can review the bound evidence and approve this account and limit."
    elif state == "approved":
        next_step = (
            "Ask the approving operator to activate the reviewed recording."
            if world["checks"]
            else "Resume to verify input and ledger before asking the operator to activate."
        )
    elif state == "withdrawn":
        next_step = (
            "Reconcile the recorded obligations. Use a fresh review for a new campaign."
            if complete
            else "Resume to acknowledge the stop. Outstanding orders remain charged."
        )
    elif state == "reapproval_required":
        next_step = "Have the designated operator approve the restored scope again."
    elif state in ("gap", "scope_changed", "unreconciled", "revoked", "expired"):
        next_step = "Submit fresh matching evidence. Use a new campaign for changed scope."
    elif state == "recheck_required":
        next_step = (
            "The operator can recheck the verified scope and expiry."
            if world["checks"]
            else "Resume once to verify the original input and the current ledger."
        )
    elif state not in ("committed", "propagated", "reconciled"):
        next_step = REMEDIES.get(
            state, "Review the original evidence and submit a corrected recording."
        )
    elif not complete:
        next_step = "Resume the original run to reconcile delivery and finish the recording."
    else:
        next_step = None
    execution = placement_plan(
        plan["strategy"], plan, evidence["binding"]["artifact"], run, decision["revision"]
    )
    execution.update(
        authority=decision["goal"],
        approved_version=decision["target_version"],
        account=evidence["binding"]["account"],
        external=False,
    )
    progress = {
        "stage": stage,
        "state": state,
        "complete": complete,
        "allowed": decision["active"] and not archive,
        "next": next_step,
        "trade": False,
        "trading": False,
        "decision": decision,
        **({"missing_capability": world["missing"]} if world.get("missing") else {}),
        "proof": evidence["proof"],
        "binding": evidence["binding"],
        "review_scope": world["review_scope"],
        "history": evidence["history"],
        "evaluation": evidence["report"]["outcome"],
        "first_difference": evidence["report"]["first_difference"],
        "simulation": evidence["simulation"],
        "rows": sim["rows"] if sim else [],
        "applied_positions": sim["rows"][-1]["positions"] if sim and sim["rows"] else [],
        "execution": execution,
        "orders": world["orders"],
        "posted": world["journal"],
        "account": world["book"],
        "stops": world["stops"],
        "support": evidence["support"],
        "reuse": world["reuse"],
        "verified": world["checks"],
        "trace": {
            "timing": evidence["timing"],
            "events": world["history"],
            "delivery": delivery,
            "head": world["head"],
        },
    }
    progress["lifecycle"] = lifecycle(progress)
    return progress


class Campaigns:
    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel):
        self.settings, self.db, self.kernel = settings, db, kernel
        self.instance = secrets.token_hex(16)
        self.world = settings.channel("world")
        self.used = False
        db.executescript(DDL)

    def _delivery(self, run: str, claim: dict) -> dict | None:
        decision = claim["decision"]
        if not decision["goal"]:
            return None
        data = self.db.execute(
            "select * from deliveries where run=? and version=?", (run, decision["target_version"])
        ).fetchone()
        if data is None:
            verify(decision["phase"] == "committed", "missing_delivery")
            return None
        verify(data["proof"] == claim["proof"] and data["goal"] == decision["goal"], "delivery")
        return dict(data)

    def _deliver(self, run: str, claim: dict):
        decision = claim["decision"]
        with self.db:
            self.db.execute(
                "insert or ignore into deliveries values(?,?,?,?,?)",
                (run, decision["target_version"], claim["proof"], decision["goal"], time.time_ns()),
            )
        verify(self._delivery(run, claim) is not None, "delivery")

    def _evaluate(self, run: str, digest: str, subject: str, body: Campaign, accepted_ns: int) -> dict:
        grant = self.world.call(
            {"op": "admit", "subject": subject, "world": "paper", "action": "campaign"}
        )
        worker = body.trial.placement == "worker"
        evidence = evaluate(
            self.settings,
            self.kernel,
            subject,
            run,
            grant["version"],
            body,
            accepted_ns,
            self.used and not worker,
        )
        self.used = self.used or not worker
        with self.db:
            self.db.execute(
                "insert into evaluations values(?,?,?,?,0)",
                (run, digest, fingerprint(evidence), encode(evidence)),
            )
        return evidence

    def _replay(self, body: Campaign, evidence: dict) -> str:
        trial = body.trial
        history = trial.recording["history"] + body.backfill
        worker = trial.placement == "worker"
        with Kernel(self.settings.kernel) if worker else nullcontext(self.kernel) as kernel:
            replay = kernel(
                "strategyReplay",
                strategy=trial.strategy,
                recording={**trial.recording, "history": history},
                evaluation="incremental",
            )
        sim = evidence["report"]["simulation"]
        rows = checked_recording(evidence["plan"], evidence["binding"]["run"], replay["rows"])
        if (
            replay["logical"] != trial.strategy
            or sim["rows"] != rows
            or sim["inventory"] != replay["state"]["inventory"]
            or sim["applied"] != replay["state"]["applied"]
        ):
            raise Failure("different_result", stage="campaign_replay")
        return fingerprint(rows)

    def handle(self, request: dict, pause: str | None) -> dict:
        lookup = request.get("operation") == "lookup"
        required = {
            "op",
            "operation",
            "world",
            "subject",
            "run",
            "plan",
            "artifact",
            "accepted_ns",
            "original_owner",
        }
        fields(request, required if lookup else required | {"dag"})
        if request["world"] != "paper" or request["operation"] not in ("lookup", "run"):
            raise Failure("forbidden", stage="campaign")
        run, subject, build = (identifier(request[k]) for k in ("run", "subject", "artifact"))
        plan = request["plan"]
        digest = fingerprint([subject, run, build, plan])
        original = request["original_owner"]
        if type(original) is not bool:
            raise Failure("invalid_input")

        def send(operation, **values):
            return self.world.call(
                dict(
                    op="campaign_state",
                    operation=operation,
                    run=run,
                    subject=subject,
                    digest=digest,
                    worker=self.instance,
                    original_owner=original,
                    **values,
                )
            )

        claim = send("inspect")
        job = self.db.execute("select * from evaluations where run=?", (run,)).fetchone()
        body = None
        if not lookup:
            body = parse(request["dag"], self.kernel)
            if not isinstance(body, Campaign) or body.plan() != plan:
                raise Failure("request_conflict", stage="campaign")
        if job is None:
            verify(not claim["decision"], "missing_evaluation")
            if not original:
                return prior_owner(accepted())
            if lookup:
                return accepted()
            if self.settings.artifact != build:
                return hold(accepted(), "artifact_mismatch")
            evidence = self._evaluate(run, digest, subject, body, natural(request["accepted_ns"]))
        else:
            evidence = decode(job["evidence"])
            verify(job["digest"] == digest and job["seal"] == fingerprint(evidence), "evaluation")
            verify(evidence["plan"] == plan and evidence["binding"]["run"] == run, "assessment")
            if job["registered"]:
                verify(claim["decision"] is not None, "missing_review")
        if not claim["decision"]:
            if lookup or not original:
                return accepted() if original else prior_owner(accepted())
            claim = send("register", evidence=evidence)
        verify(claim["proof"] == evidence["proof"], "claim")
        if not lookup and (job is None or not job["registered"]):
            with self.db:
                self.db.execute("update evaluations set registered=1 where run=?", (run,))

        def status():
            return describe(evidence, claim, self._delivery(run, claim), not original)

        if lookup:
            return status()
        decision = claim["decision"]
        self._delivery(run, claim)
        if decision["goal"] != "stop":
            if (
                not original
                or build != self.settings.artifact
                or evidence["finding"] is not None
                or decision["reason"] not in (None, "missing_approval", "recheck_required")
            ):
                return status()
            if not claim["checks"]:
                self._replay(body, evidence)
                claim = send(
                    "verify", proof=claim["proof"], assessment=evidence["binding"]["assessment"]
                )
                decision = claim["decision"]
            if not decision["goal"] or decision["reason"]:
                return status()
        if pause == "committed":
            return status()
        if decision["phase"] == "committed":
            self._deliver(run, claim)
            claim = send("apply", revision=decision["revision"], proof=claim["proof"])
            decision = claim["decision"]
        if pause == "propagated":
            return status()
        if decision["phase"] == "propagated":
            self._delivery(run, claim)
            claim = send("reconcile", revision=decision["revision"], proof=claim["proof"])
            decision = claim["decision"]
        if pause == "reconciled" or not decision["active"] or claim["complete"]:
            return status()
        try:
            result = self._replay(body, evidence)
            claim = send(
                "record",
                revision=decision["revision"],
                proof=claim["proof"],
                result=result,
                pause=pause == "first_record",
            )
        except Failure as exc:
            if exc.code in ("connection_failed", "read_revoked", "unauthorized", "outcome_unknown"):
                raise
            claim = send("inspect")
            return recording_failure(status(), exc.code)
        return status()
