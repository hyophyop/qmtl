"""Single WorldService writer for approved recording and scoped reductions."""

from __future__ import annotations

from dataclasses import replace
import secrets
import sqlite3
import time

from . import campaign_book as book
from . import reuse
from . import campaign_store as store
from .campaign_observation import event_action, review_scope
from .config import Settings
from .kernel import Kernel
from .recording import fingerprint
from .transport import Failure, fields, identifier, natural


def proposal(file: store.File) -> dict:
    evidence = file.evidence
    simulation = evidence["report"].get("simulation")
    demand = simulation["peak"] if simulation and not evidence["finding"] else 0
    return dict(
        author=file.subject,
        account=file.account,
        demand=demand,
        ceiling=evidence["limit"],
        hold=evidence["finding"],
        proof=file.proof,
    )


def select(scope: str, file: store.File, other: store.File) -> bool:
    if file.run == other.run:
        return True
    return (scope == "world" or (scope == "account" and file.account == other.account)) and (
        other.evidence["binding"]["execution"] == "paper"
    )


def append_indices(file: store.File, prior: list[dict], pause: bool) -> list[int]:
    possible = book.prepared(file)
    stop = len(possible)
    if pause:
        stop = next((n + 1 for n, r in enumerate(possible) if r[1] in book.COMMANDS), stop)
    store.retained([x["n"] for x in prior] == list(range(len(prior))))
    return list(range(len(prior), stop))


class CampaignAuthority:
    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel, grant):
        self.settings, self.db, self.kernel, self.grant = settings, db, kernel, grant
        self.instance = secrets.token_hex(16)

    def _epoch(self, worker: str) -> str:
        return fingerprint([self.instance, worker])

    def _environment(self, file: store.File, worker: str) -> dict:
        binding = file.evidence["binding"]
        access = self.grant(file.subject)
        return dict(
            now=time.time_ns(),
            owner=file.custody == self.settings.custody,
            build=binding["artifact"] == self.settings.artifact,
            read=access["read"] and binding["revision"] == access["version"],
            generation=self._epoch(worker),
            review=self.settings.review.missing(file.evidence["plan"]["strategy"]) is None,
        )

    def _decision(self, file: store.File, worker: str, *, event=None, risk=None) -> dict:
        return self.kernel(
            "campaignGate",
            proposal=proposal(file),
            history=[*file.history, *([event] if event else [])],
            env=self._environment(file, worker),
            **({"risk": risk} if risk is not None else {}),
        )

    def _transition(self, file: store.File, worker: str, action: list, cause: str) -> store.File:
        event = dict(
            action=action,
            proof=file.proof,
            revision=file.version,
            env=self._environment(file, worker),
        )
        self._decision(file, worker, event=event)
        store.append(self.db, file, cause, event)
        return store.require(self.db, file.run)

    def _targets(self, file: store.File, scope: str) -> list[store.File]:
        if scope == "strategy":
            return [file]
        # A broken seal outside the requested account must not veto its stop.
        rows = (
            self.db.execute(
                "select run from campaigns where account=? order by run", (file.account,)
            )
            if scope == "account"
            else self.db.execute("select run from campaigns order by run")
        )
        files = (file if run == file.run else store.require(self.db, run) for (run,) in rows)
        return [other for other in files if select(scope, file, other)]

    def _limits(self, request: dict) -> dict:
        fields(request, {"op", "action", "run", "proof", "revision", "at_ns", "attempt"})
        file = store.require(self.db, identifier(request["run"]))
        if file.proof != identifier(request["proof"]):
            raise Failure("different_lineage", stage="review")
        if file.version != natural(request["revision"]):
            raise Failure("version_conflict", stage="review")
        store.stop_groups(self.db, file)
        attempt = request["attempt"]
        if not isinstance(attempt, list) or not attempt or attempt[0] not in (
            "expose", "reduce", "inquire", "reconcile"
        ):
            raise Failure("invalid_input", stage="review")
        decision = self._checked(file, file.worker, attempt, natural(request["at_ns"]))
        return {
            "run": file.run, "revision": file.version, "proof": file.proof,
            "scope": ["paper", file.run, file.account, "X"], "attempt": attempt,
            **decision["limits"],
        }

    def _checked(self, file: store.File, worker: str, attempt: list, start: int | None) -> dict:
        view = book.View(self.db, file)
        account = book.reconcile(view, self.kernel, file.account)
        position = book.exposure(view, file, account)
        risk = dict(
            run=file.run, attempt=attempt, book=position,
            at_ns=time.time_ns() if start is None else start,
            channel=True, prior=True, recovery=account["ledger"]["can_reserve"],
        )
        return self._decision(file, worker, risk=risk)

    def operate(self, actor: str, request: dict) -> dict:
        if actor != "operator":
            raise Failure("forbidden", stage="review")
        if request.get("action") == "limits":
            return self._limits(request)
        action = store.instruction(actor, request)
        run, key = identifier(request["run"]), identifier(request["id"])
        version, proof = natural(request["revision"]), identifier(request["proof"])
        with self.db:
            old = store.receipt(self.db, key, request)
            if old is not None:
                return old
            original = store.require(self.db, run)
            if action[0] not in ("stop", "notice"):
                store.stop_groups(self.db, original)
            if original.proof != proof:
                raise Failure("different_lineage", stage="review")
            if original.version != version:
                raise Failure("version_conflict", stage="review")
            scope = action[2] if action[0] == "stop" else "strategy"
            targets = self._targets(original, scope)
            decisions = []
            notice_applied = None
            for file in targets:
                worker = file.worker
                kind = action[0]
                # Only these commands branch on the previous decision.
                # Every new transition still validates the entire prefix.
                current = self._decision(file, worker) if kind in ("stop", "notice", "recheck") else None
                if kind == "notice":
                    if current["goal"] != "stop":
                        raise Failure("pending_input", stage="notice")
                    notice_applied = book.late_notice(self.db, file, action[2])
                    decision = current
                elif kind == "stop" and current["goal"] == "stop":
                    decision = current
                else:
                    if kind in ("recheck", "activate") and file.checked != self._epoch(worker):
                        raise Failure("recheck_required", stage="review")
                    if kind == "recheck" and current["reason"] != "recheck_required":
                        raise Failure(current["reason"] or "request_conflict", stage="review")
                    change = event_action(file, current, action)
                    file = self._transition(file, worker, change, key)
                    if kind == "activate":
                        book.enroll(self.db, file)
                    decision = self._decision(file, worker)
                    if kind == "tick" and decision["reason"] not in (None, "missing_approval"):
                        # A healthy signal alone cannot validate an old replay.
                        self.db.execute("update campaigns set checked='' where run=?", (file.run,))
                decisions.append(
                    {"run": file.run, "slot": file.slot, "account": file.account, **decision}
                )
            # Reductions are effective before executor acknowledgement. A
            # damaged journal cannot veto a stop for otherwise healthy runs.
            accounts = {f.account for f in targets}
            balances = {}
            for account in accounts:
                try:
                    state = book.reconcile(book.View(self.db), self.kernel, account)
                    balances[account] = {
                        "summary": state["summary"],
                        "allocation": state["allocation"],
                        "pending": state["ledger"]["outstanding"],
                    }
                except Failure as exc:
                    if action[0] != "stop":
                        raise
                    balances[account] = {"state": "recovery_required", "reason": exc.code}
            result = dict(
                id=key,
                run=run,
                actor=actor,
                action=action[0],
                decisions=decisions,
                balances=balances,
                pending=[d["run"] for d in decisions if d["unacknowledged"]],
                notice_applied=notice_applied,
                trade=False,
            )
            store.save(self.db, key, request, result)
        return result

    def _stops(self, file: store.File, view: book.View, ledger: dict, current: dict) -> list[dict]:
        accounts = {file.account: ledger}
        details = []
        for run, requests in sorted(store.stop_groups(self.db, file).items()):
            other = view.file(run)
            decision = current if run == file.run else self._decision(other, other.worker)
            store.retained(decision["goal"] == "stop")
            # Requests can overlap. These cuts belong to the single withdrawal
            # that the executor actually applied, including after restart.
            target = decision["target_version"]
            cuts = {event["action"][0]: event for event in other.history[target - 2:]}
            if other.account not in accounts:
                accounts[other.account] = book.reconcile(view, self.kernel, other.account)
            obligations = book.exposure(view, other, accounts[other.account])
            details.append(
                dict(
                    run=run, requests=requests, slot=other.slot, account=other.account,
                    phase=decision["phase"], pending=decision["unacknowledged"],
                    executor=cuts["stop"]["env"]["generation"],
                    handoff=cuts["stop"]["action"][1],
                    applied_ns=cuts["apply"]["env"]["now"] if "apply" in cuts else None,
                    applied_by=cuts["apply"]["env"]["generation"] if "apply" in cuts else None,
                    reconciled_ns=cuts["reconcile"]["env"]["now"] if "reconcile" in cuts else None,
                    status={
                        "committed": "awaiting_apply",
                        "propagated": "awaiting_reconciliation",
                        "reconciled": "acknowledged",
                    }[decision["phase"]],
                    obligations=obligations,
                )
            )
        return details

    def _reuse(self, file: store.File, view: book.View) -> dict:
        # Diagnostics only. Limit comparisons to the caller's own account
        # and a bounded recent window. No authority is derived from the list.
        scope = (self.grant(file.subject), self.settings.custody, self.settings.artifact)
        producer = reuse.observation(file, *scope)
        comparisons = []
        more = False
        if producer:
            rows = self.db.execute(
                "select run from campaigns where subject=? and account=? and run!=? order by rowid desc limit 33",
                (file.subject, file.account, file.run),
            ).fetchall()
            more = len(rows) > 32
            readers = [
                (run, snapshot)
                for (run,) in rows[:32]
                if (snapshot := reuse.observation(view.file(run), *scope)) is not None
            ]
            if readers:
                comparisons = reuse.compare(self.kernel, producer, readers)
        return dict(snapshot=producer, comparisons=comparisons, more=more, execution="independent")

    def _status(self, file: store.File, worker: str, original: bool) -> dict:
        authority = self._decision(file, worker)
        if not original and authority["goal"] != "stop":
            authority = {**authority, "active": False, "reason": "authority_changed"}
        view = book.View(self.db, file)
        history = view.records(file)
        ledger = book.reconcile(view, self.kernel, file.account)
        stops = self._stops(file, view, ledger, authority)
        missing = self.settings.review.missing(file.evidence["plan"]["strategy"])
        commands = []
        for row in history:
            i, op, *_ = row["record"]
            if op in book.COMMANDS:
                commands.append(file.evidence["report"]["simulation"]["rows"][i - 1]["command"])
        return dict(
            decision=dict(authority, candidate_hold=file.evidence["finding"]),
            review_scope=review_scope(file, authority),
            missing=missing.consumer() if missing else None,
            reuse=self._reuse(file, view),
            checks=original and file.checked == self._epoch(worker),
            recorded=len(history),
            journal=[row["record"] for row in history],
            orders=commands,
            book=ledger,
            stops=stops,
            history=[dict(cause=k, **e) for k, e in zip(file.causes, file.history, strict=True)],
            proof=file.proof,
            head=file.head,
            complete=bool(
                authority["goal"] == "stop"
                and authority["phase"] == "reconciled"
                or authority["goal"] == "record"
                and authority["phase"] == "reconciled"
                and len(history) == len(book.prepared(file))
            ),
        )

    def handle(self, request: dict) -> dict:
        access = {"op", "run", "subject", "worker", "digest", "operation", "original_owner"}
        op = identifier(request.get("operation"))
        more = {
            "inspect": set(),
            "register": {"evidence"},
            "verify": {"proof", "assessment"},
            "apply": {"revision", "proof"},
            "reconcile": {"revision", "proof"},
            "record": {"revision", "proof", "result", "pause"},
        }
        if op not in more:
            raise Failure("unsupported_operation", stage="campaign")
        fields(request, access | more[op])
        run, subject, worker, digest = (
            identifier(request[name]) for name in ("run", "subject", "worker", "digest")
        )
        if type(request["original_owner"]) is not bool:
            raise Failure("invalid_input")
        access = self.grant(subject)
        if not access["read"]:
            raise Failure("read_revoked", stage="campaign")
        with self.db:
            file = store.load(self.db, run)
            if op == "register" and file is None:
                if not request["original_owner"]:
                    raise Failure("authority_changed", stage="campaign")
                evidence = request["evidence"]
                binding = evidence["binding"]
                if (
                    binding["project"] != self.settings.project
                    or binding["world"] != "paper"
                    or binding["revision"] != access["version"]
                    or binding["artifact"] != self.settings.artifact
                ):
                    raise Failure("recovery_required", stage="assessment")
                self.settings.review.check(evidence["plan"]["strategy"])
                store.register(
                    self.db,
                    run,
                    subject,
                    self.settings.custody,
                    digest,
                    evidence,
                    worker,
                    self._epoch(worker),
                )
                file = store.require(self.db, run)
            if file is None:
                if op == "inspect":
                    return {"decision": None}
                raise Failure("recovery_required", stage="campaign")
            if file.subject != subject or file.digest != digest:
                raise Failure("request_conflict", stage="campaign")
            if op == "register" and file.evidence != request["evidence"]:
                raise Failure("request_conflict", stage="assessment")
            if op in ("inspect", "register"):
                return self._status(file, worker, request["original_owner"])
            if file.proof != identifier(request["proof"]):
                raise Failure("different_lineage", stage="campaign")
            decision = self._decision(file, worker)
            if not request["original_owner"] and decision["goal"] != "stop":
                raise Failure("authority_changed", stage="campaign")
            if op == "verify":
                if request["assessment"] != file.evidence["binding"]["assessment"]:
                    raise Failure("different_result", stage="assessment")
                if decision["reason"] not in (None, "missing_approval", "recheck_required"):
                    raise Failure(decision["reason"], stage="assessment")
                book.reconcile(book.View(self.db, file), self.kernel, file.account)
                self.db.execute(
                    "update campaigns set worker=?,checked=? where run=?",
                    (worker, self._epoch(worker), run),
                )
                file = replace(file, worker=worker, checked=self._epoch(worker))
            elif natural(request["revision"]) != file.version:
                raise Failure("version_conflict", stage="delivery")
            elif op in ("apply", "reconcile"):
                file = self._transition(file, worker, [op], fingerprint([run, file.version, op]))
            else:
                if type(request["pause"]) is not bool:
                    raise Failure("invalid_input")
                if not decision["active"]:
                    raise Failure(decision["reason"] or "pending_input", stage="recording")
                if request["result"] != fingerprint(file.evidence["report"]["simulation"]["rows"]):
                    raise Failure("different_result", stage="recording")
                prior = book.journal(self.db, file)
                indices = append_indices(file, prior, request["pause"])
                # Re-read expiry at the recording boundary, after all replay
                # and comparison work. A scoped stop uses this same writer.
                current = self._checked(file, worker, ["record"], None)
                limits = current["limits"]
                if limits["effect"] != "pass":
                    raise Failure(limits["effect"], stage="recording")
                if time.time_ns() > limits["deadline_ns"]:
                    raise Failure("deadline_exceeded", stage="recording")
                book.record(self.db, file, indices)
            return self._status(file, worker, request["original_owner"])
