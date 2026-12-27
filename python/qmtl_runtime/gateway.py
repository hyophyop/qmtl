"""Gateway journal: immutable receipts, live progress, current authorization."""

from __future__ import annotations

import secrets
import sqlite3
import time

from .admission import Admit, Read
from .config import COMPONENTS, Settings, validate_peer
from .kernel import Kernel
from .market_plan import MAX_CONNECTIONS, MAX_STREAMS, Market
from .permissions import Access, admitted, require_current
from .receipts import Key, Receipt, Receipts, incomplete
from .runs import held
from . import forecast, recording
from .transport import Failure, decode, encode, fields, identifier

DDL = """
create table if not exists research_reports(
 run text primary key references acceptance(run), digest text not null
);
create table if not exists market_registrations(
 run text primary key references acceptance(run)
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
    def __init__(
        self,
        settings: Settings,
        db: sqlite3.Connection,
        kernel: Kernel,
        admit: Admit,
        confirm: Read | None = None,
    ):
        self.settings = settings
        self.db = db
        self.kernel = kernel
        self.admit = admit
        self.pause: str | None = None
        self.dag = settings.channel("dag")
        self.confirm = confirm
        self.world = settings.channel("world")
        db.executescript(DDL)
        self.receipts = Receipts(db, settings.project)

    def _ready(self, subject: str, previous: Access | None = None) -> dict:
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
                before = previous or admitted(self.admit(subject, "research", "lookup"))
                observed = self.dag.call({"op": "status", "subject": subject})
                require_current(before, self.admit(subject, "research", "lookup"))
                status = observed
                health.update(events=status["events"], questdb=status["storage"])
            except Failure as error:
                if error.stage == "policy" or error.code in (
                    "read_revoked",
                    "unauthorized",
                    "configuration_mismatch",
                ):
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

        streams = [
            {**pos, "actions": readiness(pos["published"], pos["contiguous"])}
            for pos in status["positions"]
        ]
        actions = streams[0]["actions"] if len(streams) == 1 else readiness(0, 0)
        return {
            **identity,
            "alive": True,
            "actions": actions,
            "service_error": reason,
            "capabilities": capability_report(identity["owner"], health),
            "streams": streams,
            "supported": [
                "market@1",
                "market-receive@1",
                "publish@1",
                "tag_query@1",
                "observe@1",
                "subtract_ticks@1",
                "mean@1",
                "questdb@1",
            ],
            "receiver": {
                "world": "research",
                "trading": False,
                "venue": "binance-spot",
                "channel": "bookTicker",
                "observation": "latest_snapshot",
                "max_symbols_per_connection": MAX_STREAMS,
                "max_connections": MAX_CONNECTIONS,
                "available": services,
            },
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

    def _plan(self, world: str, dag: dict):
        body = None
        study = forecast.supports(dag)
        paper = not study and (world == "paper" or recording.paper_body(dag))
        if isinstance(dag, dict) and dag.get("kind") == "receive":
            plan = Market.parse(dag).plan()
        elif study:
            plan = forecast.prepare(self.kernel, dag)
        elif paper:
            body = recording.parse(dag, self.kernel)
            plan = body.plan()
        else:
            plan = self.kernel("plan", dag=dag)
        identity = encode({"world": world, "action": plan["kind"], "plan": plan})
        return identity, plan, body

    def _find(self, subject: str, by: Key, value: str) -> Receipt | None:
        saved = self.receipts.find(subject, by, value)
        if saved and saved.imported:
            # A legacy receipt was sealed at upgrade, not at initial submission.
            try:
                world = identifier(decode(saved.identity)["world"])
                identity, _, _ = self._plan(world, decode(saved.dag))
            except (Failure, KeyError, TypeError) as exc:
                raise incomplete() from exc
            if saved.identity != identity:
                raise incomplete()
        return saved

    def _lookup(self, subject: str, request: dict) -> Receipt:
        by = Key.REQUEST if "request_id" in request else Key.RUN
        fields(request, {"op", by.value}, {"page"} if request["op"] == "trace" else set())
        row = self._find(subject, by, identifier(request[by.value]))
        if row is None:
            raise Failure("not_found", stage="receipt")
        return row

    def _accept(self, subject: str, request: dict, access: Access) -> Receipt:
        fields(request, {"op", "request_id", "world", "dag"})
        req = identifier(request["request_id"])
        world = identifier(request["world"])
        identity, plan, body = self._plan(world, request["dag"])
        row = self._find(subject, Key.REQUEST, req)
        if row:
            if row.identity != identity:
                raise Failure("request_conflict", stage="receipt")
            return row
        require_current(access, self.admit(subject, world, plan["kind"]))
        if body is not None:
            if isinstance(body, recording.Trial):
                recording.eligibility(body, self.settings.artifact)
            elif isinstance(body, recording.Withdrawal):
                target = self._lookup(subject, {"op": "lookup", "run": body.target})
                if decode(target.identity)["action"] != "simulate":
                    raise Failure("wrong_scope", stage="activation")
        else:
            ready = self._ready(subject, access)
            permission = ready["actions"][plan["kind"]]
            if permission not in ("ready", "waiting_history"):
                raise Failure(permission, stage="readiness")
        custody = self.settings.custody if plan["kind"] in ("simulate", "campaign") else None
        pending = Receipt(
            subject,
            req,
            secrets.token_hex(16),
            identity,
            encode(request["dag"]),
            self.settings.artifact,
            time.time_ns(),
            custody,
        )
        return self.receipts.accept(pending)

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
            return self.admit(subject, identifier(request["world"]), op)
        if op not in ("lookup", "submit", "resume", "trace", "unsubscribe"):
            raise Failure("unsupported_operation")
        access = admitted(self.admit(subject, "research", "lookup"))
        row = (
            self._accept(subject, request, access)
            if op == "submit"
            else self._lookup(subject, request)
        )
        identity = decode(row.identity)
        market = identity["action"] == "receive"
        if (op == "unsubscribe" or "page" in request) and not market:
            raise Failure("wrong_scope", stage="market")
        grant = self.admit(
            subject, identity["world"], "lookup" if op in ("lookup", "trace") else identity["action"]
        )
        require_current(access, grant)
        paper = identity["world"] == "paper"
        study = identity["action"] in forecast.ACTIONS
        receipt = {
            "accepted": True,
            "project": self.settings.project,
            "request_id": row.request_id,
            "run": row.run,
            **identity,
            "graph": recording.graph(identity["plan"]),
            **({"artifact": row.artifact} if paper or study or market else {}),
        }
        query = {"run": row.run, "subject": subject, "world": identity["world"]}
        try:
            if market:
                initial = not self.db.execute(
                    "select 1 from market_registrations where run=?", (row.run,)
                ).fetchone()
                message = dict(
                    op="market", **query, plan=identity["plan"], artifact=row.artifact,
                )
                if initial:
                    # A lost registration reply must be reconciled before any
                    # resume or unsubscribe can change the durable phase.
                    progress = self.dag.call(dict(message, operation="submit", initial=True))
                    with self.db:
                        self.db.execute("insert into market_registrations values(?)", (row.run,))
                if not initial or op != "submit":
                    if "page" in request:
                        message["page"] = request["page"]
                    progress = self.dag.call(dict(message, operation=op, initial=False))
            elif study:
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
                        artifact=row.artifact,
                        dag=decode(row.dag),
                    ),
                    operation=operation,
                    confirm=self.confirm,
                )
            elif paper:
                owner_matches = (
                    identity["action"] not in ("simulate", "campaign")
                    or row.custody == self.settings.custody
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
                            {"accepted_ns": row.accepted_ns, "original_owner": owner_matches}
                            if campaign
                            else {}
                        ),
                        "operation": "lookup" if inspect else "run",
                        **query,
                        "plan": identity["plan"],
                        "artifact": row.artifact,
                        **({} if inspect else {"dag": decode(row.dag)}),
                    }
                )
                if not owner_matches and not campaign:
                    progress = recording.prior_owner(progress)
            elif op in ("lookup", "trace"):
                progress = self.dag.call({"op": "trace" if op == "trace" else "result", **query})
            else:
                progress = self.dag.call({"op": "run", **query, "dag": decode(row.dag)})
        except Failure as error:
            if error.stage == "policy":
                raise
            if market:
                if error.code in ("connection_failed", "outcome_unknown"):
                    raise Failure("outcome_unknown", stage="dag", context={"request_id":row.request_id}) from error
                raise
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
        require_current(access, self.admit(subject, identity["world"], "lookup"))
        if op == "trace":
            progress.setdefault("trace", {})["request"] = row.proof
            progress["trace"]["current_artifact"] = self.settings.artifact
        return {"receipt": receipt, "grant": grant, "progress": progress}

    def tick(self) -> None:
        pass
