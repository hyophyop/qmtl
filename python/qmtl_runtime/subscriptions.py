"""Verified operator journals. Only the DAG owner handles publications and
placement and path changes. The world owner records allocations separately.
Each operation accepts inert facts and returns the authoritative current view.
"""

from __future__ import annotations

from hashlib import sha256
import sqlite3

from .kernel import Kernel
from .path_handoff import replay as handoff
from .transport import LIMIT, Failure, decode, encode, fields, identifier


DDL = """
create table if not exists subscription_runs(
  run text primary key, plan blob not null, total integer not null, proof blob not null
);
create table if not exists subscription_log(
  run text references subscription_runs(run), pos integer not null, request text not null,
  event blob not null, result blob not null, primary key(run,pos), unique(run,request)
);
"""


def chain(prior: bytes, request: str, event: bytes, result: bytes) -> bytes:
    # Preserve the journal format without copying a whole evidence event
    # each time a separator or a stored result is added.
    digest = sha256(prior + request.encode() + b"\0")
    digest.update(event)
    digest.update(b"\0")
    digest.update(result)
    return digest.digest()


DAG_RECORDINGS = ("subscription", "placement", "path_handoff")
_OPERATIONS = {"subscription": "subscriptions", "placement": "placementHandoff", "allocation": "allocationSeries"}


def _event_bytes(operation: str, value: object) -> bytes:
    """Only multi-consumer reviews and allocation plans carry bulk evidence."""
    raw = encode(value)
    if len(raw) > 8192:
        tag = value.get("kind") if isinstance(value, dict) else None
        if (operation, tag) not in (("placement", "review"), ("allocation", "plan")):
            raise Failure("message_limit", stage=operation)
    return raw


class Recordings:
    def __init__(self, db: sqlite3.Connection, kernel: Kernel):
        self.db, self.kernel = db, kernel
        db.executescript(DDL)
        # One replaceable result. Authority is the journal head, including
        # the snapshot applying the most recent read grant or revocation.
        self.cached: tuple[str, bytes, bytes] | None = None

    def handle(self, body: dict) -> dict:
        fields(body, {"op", "run"}, {"plan", "request", "event", "evict"})
        run = identifier(body["run"])
        # The reserved separator cannot occur in a public run name.
        kind = identifier(body["op"])
        if kind != "path_handoff" and kind not in _OPERATIONS:
            raise Failure("invalid_action")
        if kind != "subscription":
            run = f"{kind}:{run}"
        saved = self.db.execute("select * from subscription_runs where run=?", (run,)).fetchone()
        append = "event" in body
        if append:
            fields(body, {"op", "run", "request", "event"}, {"plan"})
            request = identifier(body["request"])
            event = _event_bytes(kind, body["event"])
        else:
            fields(body, {"op", "run"}, {"evict"})
            if type(body.get("evict", False)) is not bool:
                raise Failure("invalid_input")
            if body.get("evict"):
                self.cached = None

        if saved is None:
            if "plan" not in body:
                raise Failure("not_found", stage=kind)
            plan = encode(body["plan"])
            if len(plan) > 32768:
                raise Failure("message_limit", stage=kind)
            total, proof = 0, sha256(plan).digest()
        else:
            plan, total, proof = saved["plan"], saved["total"], saved["proof"]
            if not (isinstance(plan, bytes) and isinstance(total, int) and total > 0 and isinstance(proof, bytes)):
                raise Failure("invalid_checkpoint", stage=kind)
            if "plan" in body and encode(body["plan"]) != plan:
                raise Failure("request_conflict", stage=kind)

        rows = self.db.execute(
            "select * from subscription_log where run=? order by pos", (run,)
        ).fetchall()
        current = sha256(plan).digest()
        old = None
        for n, row in enumerate(rows, 1):
            if (
                row["pos"] != n or not isinstance(row["request"], str)
                or not isinstance(row["event"], bytes) or not isinstance(row["result"], bytes)
            ):
                raise Failure("invalid_checkpoint", stage=kind)
            current = chain(current, row["request"], row["event"], row["result"])
            if append and request == row["request"]:
                old = row
        if current != proof or len(rows) != total:
            raise Failure("invalid_checkpoint", stage=kind)
        if old and old["event"] != event:
            raise Failure("request_conflict", stage=kind)

        def reply(frame, cache):
            result = {"frame": frame, "total": total, "cache": cache}
            if kind == "allocation" and old is not None and old["pos"] != total:
                # Only historical allocation receipts are returned. Never
                # expose an old publication view or reinstate a read grant.
                result["original"] = decode(old["result"])
            return result

        if (old or not append) and self.cached and self.cached[:2] == (run, proof):
            return reply(decode(self.cached[2]), "replay" if old else "hit")
        add = append and old is None
        # Reject an already oversized prefix before expanding its rows.
        # The kernel transport checks the exact envelope including separators.
        if (
            add and kind in _OPERATIONS
            and len(plan) + len(event) + sum(len(r["event"]) for r in rows) > LIMIT
        ):
            raise Failure("message_limit", stage=kind)
        entries = [decode(r["event"]) for r in rows]
        if add:
            entries.append(body["event"])
        if kind == "path_handoff":
            frames = handoff(decode(plan), entries)
        else:
            frames = self.kernel(_OPERATIONS[kind], plan=decode(plan), events=entries)["frames"]
        if len(frames) != len(entries) or any(
            encode(frames[i]) != r["result"] for i, r in enumerate(rows)
        ):
            raise Failure("invalid_checkpoint", stage=kind)
        result = encode(frames[-1])
        if add:
            proof = chain(current, request, event, result)
            total += 1
            with self.db:
                self.db.execute(
                    """insert into subscription_runs values(?,?,?,?)
                    on conflict(run) do update set total=excluded.total, proof=excluded.proof""",
                    (run, plan, total, proof),
                )
                self.db.execute(
                    "insert into subscription_log values(?,?,?,?,?)",
                    (run, total, request, event, result),
                )
        self.cached = (run, proof, result)
        return reply(frames[-1], "append" if add else "replay")
