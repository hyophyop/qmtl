"""Research-only submissions. The DAG owner commits rows and result together."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
import sqlite3
from typing import NamedTuple

from .admission import Read
from .config import Settings
from .forecast_history import Admission, History, Inconsistent, Observation, Refusal, evaluate, restore
from .kernel import Kernel
from .recording import fingerprint
from .receipts import Receipts
from .study_reports import (
    PARENT,
    append,
    combine,
    confirmed_digest,
    previous,
    recovery,
    study_binding,
)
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
    confirm: Read | None = None,
) -> dict:
    """Pin what the gateway actually observed before exposing a result.

    A first retry after a lost reply may meet an existing DAG commitment. Once
    confirmed here, the absence of that row means damage, never a fresh request.
    """
    run = submission["run"]
    known = confirmed_digest(db, run)
    ancestor = previous(Receipts(db, dag.project), submission["subject"], submission["plan"])
    proof = {"parents": ancestor} if ancestor is not None else {}
    if known is not None:
        # Bind the short request to the exact submission and outcome that
        # crossed this boundary. It never carries instructions to recompute.
        identity = {k: submission[k] for k in ("run", "world", "subject")}
        report = (confirm or dag.call)(
            dict(op="study", operation="confirm", expected=known, **identity, **proof)
        )
        # The stored digest covers the full public result, including the reference.
        # Reconstruct only the fixed envelope for an already confirmed success.
        if report.keys() == {"result"}:
            report = complete(study_binding(dag.project, submission), report["result"])
        if fingerprint([submission, report]) != known:
            raise recovery()
        if operation == "trace":
            trace = dict(input=submission["dag"], binding=study_binding(dag.project, submission))
            return {**report, "trace": trace}
        return report

    report = dag.call(dict(op="study", operation=operation, **submission, **proof))
    if report["state"] != "accepted":
        summary = {name: value for name, value in report.items() if name != "trace"}
        digest = fingerprint([submission, summary])
        with append(db, rows=1):
            db.execute("insert into research_reports values(?,?)", (run, digest))
            if confirmed_digest(db, run) != digest:
                raise recovery()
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


class Source(NamedTuple):
    subject: str
    market: str
    series: str
    version: int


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

    def confirmation(self) -> str:
        submission = {k: v for k, v in self.binding.items() if k != "project"}
        submission["dag"] = self.dag
        return fingerprint([submission, self.outcome])

    @property
    def source(self) -> Source:
        plan = self.binding["plan"]
        return Source(self.binding["subject"], plan["market"], plan["series"], plan["version"])

    def observations(self) -> tuple[Observation, ...]:
        rows = self.dag["quotes"] if self.dag["kind"] == "fit" else (self.dag["quote"],)
        return tuple(Observation(*row[:4], fingerprint(row)) for row in rows)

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


def disallowed_parent(binding: dict) -> Failure:
    key, _ = PARENT[binding["plan"]["kind"]]
    return Failure(key + "_not_allowed", stage="research_parent")


def require_reference(binding: dict, parent: Record) -> None:
    """Compare the requested link only after both owners agree about its target."""
    plan = binding["plan"]
    key, _ = PARENT[plan["kind"]]
    if not parent.outcome["complete"] or parent.outcome["reference"] != plan[key]:
        raise disallowed_parent(binding)
    if parent.binding["artifact"] != binding["artifact"]:
        raise Failure("artifact_mismatch", stage="research_parent")
    if any(plan[k] != parent.dag[k] for k in ("market", "series", "version")):
        raise Failure("different_lineage", stage="research_parent")


class Originals:
    """Rebuild the derived time index on reopen or external repair.

    The DAG owner publishes a new history only after its journal transaction.
    It reuses the same snapshot for reads, including repeated parent checks.
    """

    def __init__(self, db: sqlite3.Connection, project: str):
        self.db = db
        self.project = project
        self.version: int | None = None
        self.histories: dict[Source, History] = {}

    def get(self, source: Source) -> History:
        version = self.db.execute("pragma data_version").fetchone()[0]
        if self.version != version:
            self.histories = self._restore()
            self.version = version
        return self.histories.get(source, ())

    def _restore(self) -> dict[Source, History]:
        claims: dict[Source, list[Observation]] = defaultdict(list)
        checks: dict[Source, dict[int, str]] = defaultdict(dict)
        for row in self.db.execute("select run,subject,binding,dag,outcome,seal from research_runs"):
            try:
                prior = Record.restore(row, self.project)
                if prior.outcome["complete"]:
                    claims[prior.source].extend(prior.observations())
            except (Failure, ValueError, TypeError, KeyError):
                # An invalid record cannot vouch for a quote. The surviving
                # per-sequence checks still fence off the affected positions.
                continue
        invalid = set()
        for row in self.db.execute(
            "select subject,market,series,version,seq,digest from research_rows"
        ):
            scope = Source(*row[:4])
            if type(row["seq"]) is not int or row["seq"] < 1:
                # SQLite INTEGER affinity allows other values. An unlocatable
                # check cannot be ordered or allowed to affect another source.
                invalid.add(scope)
            else:
                checks[scope][row["seq"]] = row["digest"]
        return {
            key: Inconsistent() if key in invalid else restore(claims[key], checks[key])
            for key in claims.keys() | checks.keys() | invalid
        }

    def inspect(self, record: Record, *, committed: bool) -> Admission:
        decision = evaluate(self.get(record.source), record.observations(), committed=committed)
        match decision:
            case Refusal.DAMAGED:
                raise recovery()
            case Refusal.CONTENT:
                raise Failure("source_conflict", stage="research_rows")
            case Refusal.TIME:
                raise Failure("source_conflict", stage="research_time")
            case Admission():
                return decision


@dataclass(frozen=True, slots=True)
class Commitment:
    record: Record
    admission: Admission | None

    def __post_init__(self):
        if self.record.outcome["complete"] != (self.admission is not None):
            raise ValueError("only a verified source may produce a completed result")


class Studies:
    """One journal owner. No market, order or account effects are reachable."""

    def __init__(self, settings: Settings, db: sqlite3.Connection, kernel: Kernel):
        self.project = settings.project
        self.artifact = settings.artifact
        self.db = db
        self.kernel = kernel
        db.executescript(DDL)
        self.originals = Originals(db, self.project)

    def _row(self, run: str, subject: str) -> sqlite3.Row | None:
        return self.db.execute(
            "select run,subject,binding,dag,outcome,seal from research_runs where run=? and subject=?",
            (run, subject),
        ).fetchone()

    def _load(self, run: str, subject: str) -> Record | None:
        row = self._row(run, subject)
        return Record.restore(row, self.project) if row else None

    def _parents(self, binding: dict, proof: str | None) -> tuple[Record, ...]:
        """Resolve the same reader's chain before judging a submitted reference."""
        plan = binding["plan"]
        found: list[Record] = []
        while plan["kind"] in PARENT:
            key, required = PARENT[plan["kind"]]
            parent = self._load(plan[key]["run"], binding["subject"])
            if parent is None or parent.dag["kind"] != required:
                # An intact completed parent has already vouched for its own inputs.
                if proof is not None or (found and found[0].outcome["complete"]):
                    raise recovery()
                raise disallowed_parent(binding)
            found.append(parent)
            plan = parent.binding["plan"]

        parents = tuple(reversed(found))
        if combine(p.confirmation() for p in parents) != proof:
            raise recovery()
        if not parents:
            return ()
        direct = parents[-1]
        if not direct.outcome["complete"]:
            raise disallowed_parent(binding)
        try:
            for prior in parents:
                self.originals.inspect(prior, committed=True)
            for prior, successor in pairwise(parents):
                require_reference(successor.binding, prior)
        except Failure:
            raise recovery() from None
        require_reference(binding, direct)
        return parents

    def _evaluate(self, binding: dict, dag: dict, proof: str | None) -> Commitment:
        if binding["artifact"] != self.artifact:
            raise Failure("artifact_mismatch", stage="research_build")
        if encode(prepare(self.kernel, dag)) != encode(binding["plan"]):
            raise recovery()
        try:
            parents = self._parents(binding, proof)
            result = self.kernel("researchRun", dag=dag, parents=[p.dag for p in parents])
            outcome = Record(binding, dag, complete(binding, result))
            return Commitment(outcome, self.originals.inspect(outcome, committed=False))
        except Failure as error:
            if error.code in (*TRANSIENT, *UNAUTHORIZED, "recovery_required"):
                raise
            return Commitment(Record(binding, dag, blocked(error)), None)

    def _check_points(self, record: Record) -> None:
        # Training uses a contiguous window. A forecast or grade has one quote.
        points = record.observations()
        rows = self.db.execute(
            """select seq,digest from research_rows where subject=? and market=?
               and series=? and version=? and seq between ? and ? order by seq""",
            (*record.source, points[0].seq, points[-1].seq),
        )
        if [tuple(row) for row in rows] != [(p.seq, p.digest) for p in points]:
            raise recovery()

    def _commit(self, pending: Commitment) -> Record:
        record, admission = pending.record, pending.admission
        identity = record.identity
        additions = admission.additions if admission else ()
        with append(self.db, rows=1 + len(additions)):
            self.db.execute("insert into research_runs values(?,?,?,?,?,?)", identity)
            if additions:
                self.db.executemany(
                    "insert into research_rows values(?,?,?,?,?,?)",
                    ((*record.source, point.seq, point.digest) for point in additions),
                )
            # Verify what will survive this transaction before publishing the history.
            row = self._row(identity[0], identity[1])
            if row is None or tuple(row) != identity:
                raise recovery()
            if admission:
                self._check_points(record)
        if admission and admission.additions:
            self.originals.histories[record.source] = admission.history
        return record

    def _verified(self, stored: Record, proof: str | None) -> dict:
        if stored.outcome["complete"]:
            try:
                self.originals.inspect(stored, committed=True)
                self._parents(stored.binding, proof)
            except Failure:
                raise recovery() from None
        return stored.outcome

    def _confirm(self, request: dict, proof: str | None) -> dict:
        fields(request, {"op", "operation", "world", "run", "subject", "expected"})
        stored = self._load(identifier(request["run"]), identifier(request["subject"]))
        if not stored:
            raise recovery()
        if request["expected"] != stored.confirmation():
            raise recovery()
        outcome = self._verified(stored, proof)
        return {"result": outcome["result"]} if outcome["complete"] else outcome

    def handle(self, request: dict) -> dict:
        if request.get("world") != "research":
            raise Failure("forbidden", stage="research")
        proof = None
        if "parents" in request:
            request = request.copy()
            proof = identifier(request.pop("parents"))
        if request.get("operation") == "confirm":
            return self._confirm(request, proof)
        fields(request, {"op", "operation", "subject", "world", "run", "artifact", "plan", "dag"})
        if request["operation"] not in ("run", "lookup", "trace"):
            raise Failure("forbidden", stage="research")
        binding = study_binding(self.project, request)
        dag = request["dag"]
        if not supports(dag) or not supports(binding["plan"]):
            raise recovery()
        if fingerprint(dag) != binding["plan"].get("input"):
            raise recovery()
        stored = self._load(binding["run"], binding["subject"])
        if stored:
            if encode(binding) != encode(stored.binding) or encode(dag) != encode(stored.dag):
                raise recovery()
            self._verified(stored, proof)
        elif request["operation"] == "run":
            stored = self._commit(self._evaluate(binding, dag, proof))
        else:
            return blocked(Failure("accepted", stage="accepted"))
        if request["operation"] == "trace":
            return {**stored.outcome, "trace": dict(input=stored.dag, binding=stored.binding)}
        return stored.outcome
