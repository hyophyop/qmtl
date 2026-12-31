"""Operator-only reconciliation of imports. Replays are stateless counterfactuals."""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3
import time

from .kernel import Kernel
from .recording import fingerprint
from .subscriptions import Recordings
from .transport import Failure, decode, encode, fields, identifier, natural

DDL = """
create table if not exists statement_heads(
    account text primary key, revision integer not null, head text not null
);
create table if not exists statement_batches(
    id text primary key, account text not null references statement_heads(account),
    revision integer not null, intake blob not null, receipt blob not null,
    unique(account,revision)
);
"""


def intact(valid: bool):
    if not valid:
        raise Failure("recovery_required", stage="statement_history")


@dataclass(frozen=True, slots=True)
class Batch:
    account: str
    source: str
    key: str
    base: int
    header: bytes
    observations: bytes

    @classmethod
    def parse(cls, request: dict) -> Batch:
        fields(request, {"op", "action", "id", "revision", "source", "input"})
        data = fields(request["input"], {"domain", "scope", "cash", "opening", "capacity", "events"})
        if (
            request["op"] != "portfolio"
            or request["action"] != "statement"
            or data["domain"] != "statement"
        ):
            raise Failure("wrong_domain", stage="intake")
        key = identifier(request["id"])
        base = natural(request["revision"])
        source = identifier(request["source"])
        name = fields(
            data["scope"],
            {"account", "world", "market", "currency", "schema", "rule", "lot", "scale", "round"},
        )
        account = identifier(name["account"])
        events = data["events"]
        if not isinstance(events, list) or not events:
            raise Failure("invalid_input", stage="intake")
        for entry in events:
            if not isinstance(entry, list) or len(entry) < 2:
                raise Failure("invalid_input", stage="intake")
            if entry[0] == "statement" and (len(entry) < 3 or entry[2] != source):
                raise Failure("different_lineage", stage="intake")
        header = encode({k: v for k, v in data.items() if k != "events"})
        return cls(account, source, key, base, header, encode(events))


@dataclass(frozen=True, slots=True)
class History:
    account: str
    batches: tuple[Batch, ...] = ()
    receipts: tuple[bytes, ...] = ()

    @property
    def head(self):
        if not self.receipts:
            return fingerprint(["statement", self.account])
        return decode(self.receipts[-1])["head"]

    @property
    def revision(self):
        return len(self.receipts)

    def advance(self, batch: Batch, actor: str, when: int) -> History:
        if self.revision != batch.base:
            raise Failure("version_conflict", stage="intake")
        if self.batches and (
            batch.header != self.batches[0].header or batch.source != self.batches[0].source
        ):
            raise Failure("different_lineage", stage="intake")
        if batch.account != self.account or actor != "operator":
            raise Failure("forbidden", stage="intake")
        if self.receipts and when < decode(self.receipts[-1])["received_ns"]:
            raise Failure("invalid_clock", stage="intake")
        evidence = dict(
            id=batch.key,
            actor=actor,
            source=batch.source,
            received_ns=when,
            revision=self.revision + 1,
            previous=self.head,
            account=batch.account,
            digest=fingerprint([decode(batch.header), decode(batch.observations)]),
        )
        receipt = encode({**evidence, "head": fingerprint(evidence)})
        return History(self.account, (*self.batches, batch), (*self.receipts, receipt))

    def events(self):
        return [row for batch in self.batches for row in decode(batch.observations)]

    def project(self, kernel: Kernel) -> dict:
        if not self.batches:
            raise Failure("not_found", stage="statement")
        opening = decode(self.batches[0].header)
        events = self.events()
        if len(events) > 2048 or len(encode([opening, events])) > 512 * 1024:
            raise Failure("buffer_limit", stage="statement")
        observed = kernel("book", **opening, events=events)["ledger"]
        intact(not observed["can_reserve"])
        return dict(
            domain="statement",
            account=self.account,
            source=self.batches[0].source,
            revision=self.revision,
            head=self.head,
            received=len(events),
            unique=observed["audit_count"],
            ledger=observed,
            trade=False,
        )


class Portfolio:
    def __init__(self, db: sqlite3.Connection, kernel: Kernel):
        self.db, self.kernel = db, kernel
        db.executescript(DDL)
        self.allocations = Recordings(db, kernel)

    def _load(self, account: str) -> History:
        rows = self.db.execute(
            "select * from statement_batches where account=? order by revision", (account,)
        )
        saved = self.db.execute("select * from statement_heads where account=?", (account,)).fetchone()
        history = History(account)
        for record in rows:
            try:
                batch = Batch.parse(decode(record["intake"]))
                receipt = decode(record["receipt"])
                history = history.advance(batch, receipt["actor"], natural(receipt["received_ns"]))
                intact(
                    record["revision"] == history.revision
                    and record["id"] == batch.key
                    and record["receipt"] == history.receipts[-1]
                )
            except (Failure, KeyError, TypeError):
                raise Failure("recovery_required", stage="statement_history") from None
        intact(
            (saved is None and history.revision == 0)
            or (
                saved is not None
                and saved["revision"] == history.revision
                and saved["head"] == history.head
            )
        )
        return history

    def _intake(self, actor: str, request: dict):
        batch = Batch.parse(request)
        with self.db:
            history = self._load(batch.account)
            duplicate = self.db.execute(
                "select * from statement_batches where id=?", (batch.key,)
            ).fetchone()
            if duplicate:
                if duplicate["intake"] != encode(request):
                    raise Failure("request_conflict", stage="intake")
                return {"receipt": decode(duplicate["receipt"]), "trade": False}
            updated = history.advance(batch, actor, time.time_ns())
            # Project all rows in order before the only write boundary. Bad
            # continuations cannot partially apply the preceding valid rows.
            updated.project(self.kernel)
            self.db.execute(
                "insert into statement_heads values(?,?,?) on conflict(account) do update set "
                "revision=excluded.revision,head=excluded.head",
                (updated.account, updated.revision, updated.head),
            )
            receipt = updated.receipts[-1]
            self.db.execute(
                "insert into statement_batches values(?,?,?,?,?)",
                (batch.key, batch.account, updated.revision, encode(request), receipt),
            )
        return {"receipt": decode(receipt), "trade": False}

    def operate(self, actor: str, request: dict):
        if actor != "operator":
            raise Failure("forbidden", stage="portfolio")
        action = identifier(request.get("action"))
        if action == "allocation":
            keys = {"plan", "request", "event", "evict"}
            fields(request, {"op", "action", "account"}, keys)
            account = identifier(request["account"])
            if "plan" in request:
                try:
                    destination = request["plan"]["binding"]["schema"]["account"]
                except (TypeError, KeyError):
                    raise Failure("incompatible_schema", stage="allocation") from None
                if account != destination:
                    raise Failure("wrong_scope", stage="allocation")
            recording = {key: request[key] for key in keys if key in request}
            return self.allocations.handle(dict(op="allocation", run=account, **recording))
        if action == "statement":
            return self._intake(actor, request)
        if action == "inspect":
            fields(request, {"op", "action", "account"}, {"revision"})
            history = self._load(identifier(request["account"]))
            version = natural(request.get("revision", history.revision))
            if version == 0 or version > history.revision:
                raise Failure("not_found", stage="statement")
            cut = History(history.account, history.batches[:version], history.receipts[:version])
            return {
                **cut.project(self.kernel),
                "receipt": decode(cut.receipts[-1]),
                "input": {**decode(cut.batches[0].header), "events": cut.events()},
                "current_revision": history.revision,
            }
        if action not in ("book", "rebalance", "contribution", "diversification"):
            raise Failure("unsupported_operation", stage="portfolio")
        fields(request, {"op", "action", "input"})
        data = request["input"]
        if not isinstance(data, dict) or "op" in data:
            raise Failure("invalid_input", stage="portfolio")
        if action == "book" and data.get("domain") != "recording":
            raise Failure("wrong_domain", stage="portfolio")
        observed = self.kernel(action, **data)
        return dict(action=action, trial=True, trade=False, result=observed)
