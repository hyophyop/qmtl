"""DAG owner's recorded subscriptions. The input alphabet contains publications,
never source quotes or executable functions. All read decisions come from the
recorded authoritative snapshots. The service exposes this to operators only.
"""

from __future__ import annotations

from hashlib import sha256
import sqlite3

from .kernel import Kernel
from .transport import Failure, decode, encode, fields, identifier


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
    return sha256(prior + request.encode() + b"\0" + event + b"\0" + result).digest()


class Subscriptions:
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
        operation = "subscriptions"
        if body["op"] == "placement":
            run, operation = f"placement:{run}", "placementHandoff"
        saved = self.db.execute("select * from subscription_runs where run=?", (run,)).fetchone()
        append = "event" in body
        if append:
            fields(body, {"op", "run", "request", "event"}, {"plan"})
            request = identifier(body["request"])
            event = encode(body["event"])
            if len(event) > 8192:
                raise Failure("message_limit", stage="subscription")
        else:
            fields(body, {"op", "run"}, {"evict"})
            if type(body.get("evict", False)) is not bool:
                raise Failure("invalid_input")
            if body.get("evict"):
                self.cached = None

        if saved is None:
            if "plan" not in body:
                raise Failure("not_found", stage="subscription")
            plan = encode(body["plan"])
            if len(plan) > 32768:
                raise Failure("message_limit", stage="subscription")
            total, proof = 0, sha256(plan).digest()
        else:
            plan, total, proof = saved["plan"], saved["total"], saved["proof"]
            if "plan" in body and encode(body["plan"]) != plan:
                raise Failure("request_conflict", stage="subscription")
        if not append and self.cached and self.cached[:2] == (run, proof):
            return {"frame": decode(self.cached[2]), "total": total, "cache": "hit"}

        rows = self.db.execute(
            "select * from subscription_log where run=? order by pos", (run,)
        ).fetchall()
        current = sha256(plan).digest()
        old = None
        for n, row in enumerate(rows, 1):
            if row["pos"] != n:
                raise Failure("invalid_checkpoint", stage="subscription")
            current = chain(current, row["request"], row["event"], row["result"])
            if append and request == row["request"]:
                old = row
        if current != proof or len(rows) != total or (not append and total == 0):
            raise Failure("invalid_checkpoint", stage="subscription")
        if old and old["event"] != event:
            raise Failure("request_conflict", stage="subscription")
        # A retry names a prior request. The caller can only see the current
        # view, which was checked against this exact journal head. Keep the
        # prefix and request checks above even when no kernel replay is needed.
        if old and self.cached and self.cached[:2] == (run, proof):
            return {"frame": decode(self.cached[2]), "total": total, "cache": "replay"}
        add = append and old is None
        entries = [decode(r["event"]) for r in rows]
        if add:
            entries.append(body["event"])
        frames = self.kernel(operation, plan=decode(plan), events=entries)["frames"]
        if len(frames) != len(entries) or any(
            encode(frames[i]) != r["result"] for i, r in enumerate(rows)
        ):
            raise Failure("invalid_checkpoint", stage="subscription")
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
        # Even a repeated request returns only the latest authorized view.
        return {"frame": frames[-1], "total": total, "cache": "append" if add else "replay"}
