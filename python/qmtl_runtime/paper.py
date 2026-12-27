"""DAG Manager journal for finite paper recordings.

Only this service appends frames and commands. Recovery re-evaluates the
immutable run from the beginning and checks the durable prefix first.
"""

from __future__ import annotations

import hashlib
import sqlite3
import time

from . import operation_journal as calls, trace_comparison
from .checkpoint import RecordedPrefix, Transitions, broken, verify_history
from .config import Settings
from .kernel import Kernel
from .recording import (
    Trial,
    Withdrawal,
    accepted,
    commitments,
    eligibility,
    fingerprint,
    parse,
    placement_plan,
    prior_owner,
    remaining_prefix,
)
from .transport import REMEDIES, Failure, decode, encode, fields, identifier

DDL = """
create table if not exists paper_jobs(
 run text primary key, subject text not null, target text not null, digest text not null,
 artifact text not null, decision integer, applied_ns integer,
 prefix text not null, finalized blob, finished_ns integer
);
create table if not exists paper_frames(
 run text references paper_jobs(run), n integer, frame blob not null,
 primary key(run,n)
);
create table if not exists paper_commands(
 run text not null, n integer not null, command_id text not null,
 digest text not null, payload blob not null, ledger integer not null,
 primary key(run,command_id), foreign key(run,n) references paper_frames(run,n)
);
"""


def command_entry(run: str, n: int, row: dict) -> tuple:
    payload, version = row["command"], row["consumed"]
    raw = encode(payload)
    return (run, n, identifier(payload[0]), hashlib.sha256(raw).hexdigest(), raw, version)


def hold(progress: dict, code: str) -> dict:
    return {
        **progress,
        "complete": False,
        "state": code,
        "allowed": False,
        "next": REMEDIES.get(code, "Reconcile records and resume the original request."),
    }


class Paper:
    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel):
        self.settings, self.db, self.kernel = settings, db, kernel
        self.world = settings.channel("world")
        self.pause: str | None = None
        db.executescript(DDL + calls.DDL)

    def compare(self, request: dict) -> dict:
        fields(request, {"op", "subject", "left", "right"})
        subject = identifier(request["subject"])
        left, right = (trace_comparison.Lookup.parse(request[k]) for k in ("left", "right"))
        if left.run == right.run and left != right:
            raise Failure("request_conflict", stage="compare")

        def observe(side):
            progress = self.handle(
                dict(
                    op="paper",
                    operation="lookup",
                    subject=subject,
                    world="paper",
                    run=side.run,
                    artifact=side.artifact,
                    plan=side.plan,
                )
            )
            return trace_comparison.Observation.read(side.receipt(self.settings.project), progress)

        a = observe(left)
        b = a if left.run == right.run else observe(right)
        return trace_comparison.compare(a, b)

    def handle(self, request: dict) -> dict:
        common = {"op", "operation", "world", "subject", "run", "plan", "artifact"}
        inspect = request.get("operation") == "lookup"
        fields(request, common if inspect else common | {"dag"})
        if request["world"] != "paper" or request["operation"] not in ("lookup", "run"):
            raise Failure("forbidden", stage="paper")
        subject = identifier(request["subject"])
        run = identifier(request["run"])
        plan = request["plan"]
        kind = identifier(plan["kind"])
        target = identifier(plan.get("target", run))
        build = identifier(request["artifact"])
        digest = fingerprint([subject, run, build, plan])
        key = {"subject": subject, "run": run, "target": target}
        body = None
        if not inspect:
            body = parse(request["dag"], self.kernel)
            if body.plan() != plan:
                raise Failure("request_conflict", stage="paper")
            if isinstance(body, Trial):
                eligibility(body, build)
        grant = self.world.call({"op": "inspect_paper", **key})
        job = self._job(run, digest)
        if job and not grant["decision"]:
            # Inspection already reported lost evidence. Never recommit an
            # activation from an applied DAG job on a subsequent retry.
            return self._status(job, plan, grant, run, build)
        if not grant["same_owner"]:
            return prior_owner(self._status(job, plan, grant, run, build))
        # Once complete, a retry is a read even under a different build.
        if inspect or (job and (job["finalized"] is not None or job["finished_ns"] is not None)):
            return self._status(job, plan, grant, run, build)
        if build != self.settings.artifact:
            return hold(self._status(job, plan, grant, run, build), "artifact_mismatch")
        grant = self.world.call({"op": "commit_paper", **key, "kind": kind, "digest": digest})
        decision = grant["decision"]
        if not grant["same_owner"]:
            return prior_owner(self._status(job, plan, grant, run, build))
        if self.pause == "committed":
            return self._status(job, plan, grant, run, build)
        if grant["current"] != decision["version"]:
            return hold(self._status(job, plan, grant, run, build), "withdrawn")
        if grant["read_version"] != decision["grant_revision"]:
            return hold(self._status(job, plan, grant, run, build), "recovery_required")
        if job is None:
            with self.db:
                self.db.execute(
                    "insert into paper_jobs values(?,?,?,?,?,?,?,?,null,null)",
                    (
                        run,
                        subject,
                        target,
                        digest,
                        build,
                        decision["version"],
                        time.time_ns(),
                        fingerprint([]),
                    ),
                )
                if plan.get("operations"):
                    calls.Journal(self.db, calls.Dispatch.for_job(run, digest, plan)).mark(
                        0, initial=True
                    )
            job = self._job(run, digest)
        if self.pause == "propagated":
            return self._status(job, plan, grant, run, build)

        if isinstance(body, Withdrawal):
            original = self.db.execute(
                "select * from paper_jobs where run=? and subject=?", (target, subject)
            ).fetchone()
            # Compare the recorded obligations without fabricating a cancel
            # acknowledgement. The withdrawal owns no command slot of its own.
            rows, original_cut = self._frames(target, True)
            last = rows[-1] if rows else {}
            if original and original["finalized"] is not None:
                try:
                    if original_cut is None or original_cut.digest != original["digest"]:
                        raise broken()
                    original_cut.restore(original["finalized"])
                except Failure:
                    return hold(self._status(job, plan, grant, run, build), "recovery_required")
            self._finish(
                run,
                RecordedPrefix(digest, []),
                {
                    "target": target,
                    "reserved": last.get("reserved", 0),
                    "used": last.get("used", 0),
                    "working": last.get("working"),
                    "markets_state": last.get("markets_state", []),
                },
            )
        elif isinstance(body, Trial):
            try:
                self._execute(run, body, key, grant, digest)
            except Failure as error:
                if error.code in ("read_revoked", "forbidden", "unauthorized"):
                    raise
                return hold(self._status(job, plan, grant, run, build), error.code)
        return self._status(self._job(run, digest), plan, grant, run, build)

    def _execute(self, run: str, body: Trial, key: dict, grant: dict, digest: str):
        def compute(kernel):
            return kernel(
                "strategyReplay",
                strategy=body.strategy,
                recording=body.recording,
                evaluation="reference" if body.kind == "evaluate" else "incremental",
            )

        if body.placement == "local":
            result = compute(self.kernel)
        else:
            with Kernel(self.settings.kernel) as isolated:
                result = compute(isolated)
        if result.get("logical") != body.strategy:
            raise Failure("artifact_mismatch", stage="execution")
        recording = body.kind == "simulate"
        old, _ = self._frames(run, recording)
        rows = result["rows"]
        cut = self.pause if recording or self.pause != "first_record" else None
        plan = body.plan()
        if plan.get("operations"):
            journal = calls.Journal(self.db, calls.Dispatch.for_job(run, digest, plan))
            waiting = journal.verify(old, False)
            prior = [calls.recorded(row) for row in old]
        else:
            journal = None
            prior = old
        suffix, paused = remaining_prefix(prior, rows, cut)

        # A recording is serialized with all withdrawals delivered to this executor.
        def active():
            if self.world.call({"op": "inspect_paper", **key}) != grant:
                raise Failure("recovery_required", stage="activation")

        transitions = Transitions(digest, old, private=body.strategy.get("ir") == 3)

        def append(n, row):
            transitions.append(self._append(run, n, row, recording))

        def save_prefix():
            self.db.execute(
                "update paper_jobs set prefix=? where run=?", (transitions.marker(), run)
            )

        if journal:
            if waiting != b"[]" and not suffix:
                raise Failure("recovery_required", stage="operation")
            for n, row in enumerate(suffix, len(old) + 1):
                pending = journal.propose(n, old[-1] if old else None, row, waiting)
                if pending:
                    if cut == "first_call":
                        return
                    accepted = calls.match(pending, calls.replies(pending, row["calls"]))
                    row = dict(row, calls=accepted)
                active()
                with self.db:
                    append(n, row)
                    old.append(row)
                    save_prefix()
                    journal.mark(n)
                waiting = b"[]"
                if pending and cut == "first_result":
                    return
        else:
            active()
            with self.db:
                for n, row in enumerate(suffix, len(old) + 1):
                    append(n, row)
                save_prefix()
        if not paused:
            verified, evidence = self._frames(run, recording)
            if evidence is None or evidence.digest != digest:
                raise broken()
            if journal:
                journal.verify(verified, True)
            replayed = [calls.recorded(row) for row in verified] if journal else verified
            if rows != replayed or result["state"]["applied"] != len(body.recording["events"]):
                raise Failure("recovery_required", stage="reconciliation")
            self._finish(run, evidence, result["state"])

    def _append(self, run, n, row, recording) -> bytes:
        raw = encode(row)
        self.db.execute("insert into paper_frames values(?,?,?)", (run, n, raw))
        if recording and row["command"]:
            self.db.execute(
                "insert into paper_commands values(?,?,?,?,?,?)", command_entry(run, n, row)
            )
        return raw

    def _finish(self, run: str, evidence: RecordedPrefix, final: dict):
        with self.db:
            self.db.execute(
                "update paper_jobs set finalized=?,finished_ns=? where run=? and finalized is null",
                (encode(evidence.checkpoint(final)), time.time_ns(), run),
            )

    def _job(self, run: str, digest: str):
        job = self.db.execute("select * from paper_jobs where run=?", (run,)).fetchone()
        if job and job["digest"] != digest:
            raise Failure("request_conflict", stage="paper")
        return job

    def _frames(self, run: str, recording: bool) -> tuple[list[dict], RecordedPrefix | None]:
        frames = []
        for n, row in self.db.execute(
            "select n,frame from paper_frames where run=? order by n", (run,)
        ):
            if n != len(frames) + 1 or not isinstance(row, bytes):
                raise Failure("recovery_required", stage="recorded_prefix")
            decoded = decode(row)
            if not isinstance(decoded, dict) or "command" not in decoded:
                raise Failure("recovery_required", stage="recorded_prefix")
            frames.append(decoded)

        actual = [
            tuple(row)
            for row in self.db.execute(
                "select * from paper_commands where run=? order by n", (run,)
            )
        ]
        proof = self.db.execute(
            "select prefix,digest from paper_jobs where run=?", (run,)
        ).fetchone()
        evidence = RecordedPrefix(proof[1], frames) if proof else None
        if (evidence is None and frames) or (evidence is not None and evidence.marker != proof[0]):
            raise broken()
        expected = [
            command_entry(run, n, row)
            for n, row in enumerate(frames, 1)
            if recording and row["command"]
        ]
        if expected != actual:
            raise Failure("recovery_required", stage="commands")
        return frames, evidence

    def _status(self, job, plan: dict, grant: dict, run: str, build: str) -> dict:
        decision = grant["decision"]
        if not decision:
            return hold(accepted(), "recovery_required") if job else accepted()
        if job and (
            decision["digest"] != job["digest"]
            or decision["version"] != job["decision"]
            or (job["finalized"] is None) != (job["finished_ns"] is None)
        ):
            return hold(accepted(), "recovery_required")
        kind = plan["kind"]
        trace = {
            "decision": decision,
            "current": grant["current"],
            "applied_ns": job["applied_ns"] if job else None,
            "reconciled_ns": job["finished_ns"] if job else None,
        }
        final = job["finalized"] if job else None
        phase = commitments(decision, job["decision"] if job else None, final is not None)
        try:
            rows, evidence = self._frames(run, kind == "simulate")
            if (job is None) != (evidence is None) or (job and evidence.digest != job["digest"]):
                raise broken()
            verify_history(plan.get("strategy", {}), rows)
            if job and plan.get("operations"):
                journal = calls.Journal(self.db, calls.Dispatch.for_job(run, job["digest"], plan))
                waiting = journal.verify(rows, final is not None)
                trace["pending"] = [item["key"] for item in decode(waiting)]
            state = (
                evidence.restore(final, strategy=plan.get("strategy", {}))
                if final is not None
                else None
            )
        except Failure:
            return hold({**accepted(), "stage": "propagated", "trace": trace}, "recovery_required")
        commands = [row["command"] for row in rows if row["command"] is not None]
        active = bool(grant["allowed"] and job and build == self.settings.artifact)
        execution = (
            placement_plan(plan["strategy"], plan, build, run, decision["version"])
            if "strategy" in plan
            else None
        )
        status = {
            "stage": phase,
            "state": "complete" if final else phase,
            "complete": bool(final),
            "allowed": active,
            "trading": False,
            "next": None if final else "Resume the original request to reconcile its journal.",
            "trace": trace,
            "execution": execution,
            "rows": rows,
            "orders": commands if kind == "simulate" else [],
            "hypothetical": commands if kind == "evaluate" else [],
            "snapshot": state,
            "current_version": grant["current"],
        }
        if not final:
            if build != self.settings.artifact:
                return hold(status, "artifact_mismatch")
            if decision["version"] != grant["current"]:
                return hold(status, "withdrawn")
            if grant["read_version"] != decision["grant_revision"]:
                return hold(status, "recovery_required")
        return status
