"""Research-only submissions. The DAG owner commits rows and result together."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
import sqlite3
from typing import NamedTuple

from .config import Settings
from .kernel import Kernel
from .recording import fingerprint
from .transport import Channel, Failure, decode, encode, fields, identifier

DDL = """
create table if not exists research_runs (
 run text primary key, subject text not null, binding blob not null,
 dag blob not null, outcome blob not null, seal text not null
);
create table if not exists research_rows (
 subject text not null, market text not null, series text not null, version integer not null,
 seq integer not null, digest text not null,
 primary key(subject,market,series,version,seq)
);
"""

PARENT = {"forecast": ("model", "fit"), "grade": ("prediction", "forecast")}
ACTIONS = ("fit", "forecast", "grade")
TRANSIENT = ("kernel_unavailable", "connection_failed", "outcome_unknown")
UNAUTHORIZED = ("read_revoked", "forbidden", "unauthorized")


def supports(dag: object) -> bool:
    return isinstance(dag, dict) and dag.get("kind") in ACTIONS


def prepare(kernel: Kernel, dag: dict) -> dict:
    return {**kernel("researchPlan", dag=dag), "input": fingerprint(dag)}


def recover_or_run(
    db: sqlite3.Connection,
    dag: Channel,
    submission: dict,
    *,
    operation: str,
) -> dict:
    """Pin what the gateway actually observed before exposing a result.

    A first retry after a lost reply may meet an existing DAG commitment. Once
    confirmed here, the absence of that row means damage, never a fresh request.
    """
    run = submission["run"]
    known = db.execute("select digest from research_reports where run=?", (run,)).fetchone()
    if known and operation == "run":
        operation = "lookup"
    report = dag.call(dict(op="study", operation=operation, **submission))
    summary = {name: value for name, value in report.items() if name != "trace"}
    digest = fingerprint([submission, summary])
    if known:
        if known[0] != digest:
            raise recovery()
    elif report["state"] != "accepted":
        with db:
            db.execute("insert into research_reports values(?,?)", (run, digest))
    return report


def blocked(error: Failure) -> dict:
    return dict(
        state=error.code,
        stage=error.stage,
        next=error.remedy,
        complete=False,
        trading=False,
        orders=[],
    )


def recovery() -> Failure:
    return Failure("recovery_required", stage="research_journal")


def reference(binding: dict, result: dict) -> dict:
    return dict(run=binding["run"], digest=fingerprint(dict(binding=binding, result=result)))


def complete(binding: dict, result: dict) -> dict:
    return dict(
        state="complete",
        complete=True,
        result=result,
        reference=reference(binding, result),
        trading=False,
        orders=[],
    )


class QuoteKey(NamedTuple):
    subject: str
    market: str
    series: str
    version: int
    seq: int


class Integrity(Enum):
    VERIFIED = auto()
    NEW = auto()
    CONFLICT = auto()
    DAMAGED = auto()


def compare_quote(
    proposed: str, check: str | None, originals: frozenset[str], *, committed: bool
) -> Integrity:
    """A missing check can only mean a new row if no completed run claims it."""
    if not originals and check is None and not committed:
        return Integrity.NEW
    if check is None or originals != {check}:
        return Integrity.DAMAGED
    if proposed == check:
        return Integrity.VERIFIED
    return Integrity.DAMAGED if committed else Integrity.CONFLICT


@dataclass(frozen=True, slots=True)
class Record:
    binding: dict
    dag: dict
    outcome: dict

    @property
    def identity(self) -> tuple:
        return (
            self.binding["run"],
            self.binding["subject"],
            encode(self.binding),
            encode(self.dag),
            encode(self.outcome),
            fingerprint([self.binding, self.dag, self.outcome]),
        )

    def quotes(self):
        plan = self.binding["plan"]
        for row in self.dag["quotes"] if self.dag["kind"] == "fit" else (self.dag["quote"],):
            key = QuoteKey(
                self.binding["subject"], plan["market"], plan["series"], plan["version"], row[0]
            )
            yield key, fingerprint(row)

    @classmethod
    def restore(cls, row: sqlite3.Row, project: str) -> Record:
        # Check the complete envelope before following any stored references.
        try:
            record = cls(*(decode(row[k]) for k in ("binding", "dag", "outcome")))
            plan = record.binding["plan"]
            if (
                record.identity != tuple(row)
                or record.binding["project"] != project
                or record.binding["world"] != "research"
                or plan["kind"] not in ACTIONS
                or plan["input"] != fingerprint(record.dag)
                or record.dag["kind"] != plan["kind"]
            ):
                raise recovery()
            if record.outcome["complete"] and record.outcome != complete(
                record.binding, record.outcome["result"]
            ):
                raise recovery()
            return record
        except (Failure, ValueError, KeyError, TypeError, AttributeError):
            raise recovery() from None


class Originals:
    """Index sealed runs independently of the per-sequence checks.

    Materialize on first research use. The DAG service owns all writes and
    publishes new witnesses only after commit. Reopen or external repair
    discards the derived index. No additional journal or write lock is needed.
    """

    def __init__(self, db: sqlite3.Connection, project: str):
        self.db = db
        self.project = project
        self.version: int | None = None
        self.claims: dict[QuoteKey, frozenset[str]] = {}

    def remember(self, record: Record):
        if record.outcome["complete"]:
            for key, digest in record.quotes():
                self.claims[key] = self.claims.get(key, frozenset()) | {digest}

    def refresh(self):
        version = self.db.execute("pragma data_version").fetchone()[0]
        if self.version == version:
            return
        self.claims.clear()
        for row in self.db.execute("select run,subject,binding,dag,outcome,seal from research_runs"):
            try:
                record = Record.restore(row, self.project)
            except Failure:
                # An invalid run cannot vouch for a quote. Its surviving
                # checks alone cannot authorize a replacement, either.
                continue
            self.remember(record)
        self.version = version


class Studies:
    """One journal owner. No market, order or account effects are reachable."""

    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel):
        self.project = settings.project
        self.artifact = settings.artifact
        self.db = db
        self.kernel = kernel
        db.executescript(DDL)
        self.originals = Originals(db, self.project)

    def _load(self, run: str, subject: str) -> Record | None:
        row = self.db.execute(
            "select run,subject,binding,dag,outcome,seal from research_runs where run=? and subject=?",
            (run, subject),
        ).fetchone()
        return Record.restore(row, self.project) if row else None

    def _check_rows(self, record: Record, *, committed: bool):
        self.originals.refresh()
        conflict = False
        for key, digest in record.quotes():
            saved = self.db.execute(
                "select digest from research_rows where subject=? and market=? and series=? "
                "and version=? and seq=?",
                key,
            ).fetchone()
            decision = compare_quote(
                digest,
                saved[0] if saved else None,
                self.originals.claims.get(key, frozenset()),
                committed=committed,
            )
            if decision is Integrity.DAMAGED:
                raise recovery()
            conflict |= decision is Integrity.CONFLICT
        if conflict:
            raise Failure("source_conflict", stage="research_rows")

    def _ancestors(self, binding: dict) -> list[dict]:
        plan = binding["plan"]
        if plan["kind"] == "fit":
            return []
        key, stage = PARENT[plan["kind"]]
        ref = plan[key]
        parent = self._load(ref["run"], binding["subject"])
        if (
            not parent
            or parent.dag["kind"] != stage
            or not parent.outcome["complete"]
            or parent.outcome["reference"] != ref
        ):
            raise Failure(key + "_not_allowed", stage="research_parent")
        if parent.binding["artifact"] != binding["artifact"]:
            raise Failure("artifact_mismatch", stage="research_parent")
        if any(plan[k] != parent.dag[k] for k in ("market", "series", "version")):
            raise Failure("different_lineage", stage="research_parent")
        return [*self._verified_inputs(parent), parent.dag]

    def _verified_inputs(self, stored: Record) -> list[dict]:
        # A missing ancestor of a committed prediction indicates damage.
        # Never turn that into a new permission to fit a replacement model.
        try:
            self._check_rows(stored, committed=True)
            return self._ancestors(stored.binding)
        except Failure:
            raise recovery() from None

    def _evaluate(self, binding: dict, dag: dict) -> Record:
        if binding["artifact"] != self.artifact:
            raise Failure("artifact_mismatch", stage="research_build")
        if encode(prepare(self.kernel, dag)) != encode(binding["plan"]):
            raise recovery()
        try:
            parents = self._ancestors(binding)
            result = self.kernel("researchRun", dag=dag, parents=parents)
            outcome = Record(binding, dag, complete(binding, result))
            self._check_rows(outcome, committed=False)
            return outcome
        except Failure as error:
            if error.code in (*TRANSIENT, *UNAUTHORIZED, "recovery_required"):
                raise
            return Record(binding, dag, blocked(error))

    def _commit(self, record: Record):
        # The service is the only writer. Inspect every row before reserving
        # any, then commit the source and the decision in the same transaction.
        with self.db:
            self.db.execute("insert into research_runs values(?,?,?,?,?,?)", record.identity)
            if record.outcome["complete"]:
                self.db.executemany(
                    "insert into research_rows values(?,?,?,?,?,?) "
                    "on conflict(subject,market,series,version,seq) do nothing",
                    ((*key, digest) for key, digest in record.quotes()),
                )
        self.originals.remember(record)

    def handle(self, request: dict) -> dict:
        fields(request, {"op", "operation", "subject", "world", "run", "artifact", "plan", "dag"})
        if request["world"] != "research" or request["operation"] not in ("run", "lookup", "trace"):
            raise Failure("forbidden", stage="research")
        binding = {k: identifier(request[k]) for k in ("subject", "world", "run", "artifact")}
        binding.update(project=self.project, plan=request["plan"])
        dag = request["dag"]
        if not supports(dag) or not supports(binding["plan"]):
            raise recovery()
        if fingerprint(dag) != binding["plan"].get("input"):
            raise recovery()
        stored = self._load(binding["run"], binding["subject"])
        if stored:
            if encode(binding) != encode(stored.binding) or encode(dag) != encode(stored.dag):
                raise recovery()
            if stored.outcome["complete"]:
                self._verified_inputs(stored)
        elif request["operation"] == "run":
            stored = self._evaluate(binding, dag)
            self._commit(stored)
        else:
            return blocked(Failure("accepted", stage="accepted"))
        if request["operation"] == "trace":
            return {**stored.outcome, "trace": dict(input=stored.dag, binding=stored.binding)}
        return stored.outcome
