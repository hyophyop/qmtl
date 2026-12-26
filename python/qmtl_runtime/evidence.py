"""Cross-check read-only observations from the source and the consumer."""

from __future__ import annotations

import sqlite3
import time

from .transport import Failure, decode, encode

DDL = """
create table if not exists observations (
 run text references runs(run), n integer, input blob not null, delivered_ns integer not null,
 applied_ns integer, primary key(run,n)
);
"""
EDGES = (
    ("accepted_ns", "durable_ns"),
    ("durable_ns", "query_ns"),
    ("durable_ns", "delivered_ns"),
    ("delivered_ns", "applied_ns"),
    ("applied_ns", "ack_ns"),
)


def point(row: dict, receipt: dict | None, effect: list | None) -> dict:
    if receipt is not None and receipt["input"] != row["row"]:
        raise Failure("conflict", stage="input_evidence")
    times = {
        **row,
        "delivered_ns": receipt["delivered_ns"] if receipt else None,
        "applied_ns": receipt["applied_ns"] if receipt else None,
    }
    reversed_edges = [
        [a, b]
        for a, b in EDGES
        if times[a] is not None and times[b] is not None and times[a] > times[b]
    ]
    return {**times, "effect": effect, "clock_reversal": reversed_edges}


def reconcile(trace: dict, expected: list | None, effects: list, observations: list) -> dict:
    events = trace["events"]
    binding = trace["binding"]
    ack = binding["ack"] if binding else 0
    if ack > len(effects) or (
        effects and (not binding or not expected or effects != expected[: len(effects)])
    ):
        raise Failure("invalid_checkpoint", stage="application")
    if [row["n"] for row in events] != list(range(1, len(events) + 1)):
        raise Failure("invalid_checkpoint", stage="events")
    receipts = {r["n"]: r for r in observations}
    if any(n > len(events) or n <= 0 for n in receipts):
        raise Failure("invalid_checkpoint", stage="delivery")
    rows = [
        point(row, receipts.get(row["n"]), effects[i] if i < len(effects) else None)
        for i, row in enumerate(events)
    ]
    fields = ["accepted_ns", "durable_ns", "query_ns"]
    if expected is not None:
        fields += ["delivered_ns", "applied_ns", "ack_ns"]
    position = trace["position"]
    counts = {name: sum(row[name] is not None for row in rows) for name in fields}
    return {
        "source_key": trace["source_key"],
        "generation": trace["generation"],
        "handoffs": trace["handoffs"],
        "subscription": binding,
        "published": len(rows),
        "contiguous": position["contiguous"],
        "max_seen": position["max_seen"],
        "applied": len(effects),
        "ack": ack,
        "timestamps": counts,
        "events": rows,
        "complete_evidence": bool(rows)
        and position["contiguous"] == position["length"] == len(rows)
        and all(n == len(rows) for n in counts.values())
        and not any(r["clock_reversal"] for r in rows)
        and (expected is None or len(effects) == ack == len(rows)),
    }


class Applications:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript(DDL)

    def _rows(self, run: str):
        for i, (n, raw) in enumerate(
            self.db.execute("select n,result from applied where run=? order by n", (run,)), 1
        ):
            if n != i or not isinstance(raw, bytes):
                raise Failure("invalid_checkpoint", stage="application")
            yield raw

    def effects(self, run: str) -> list:
        try:
            effects = [decode(raw) for raw in self._rows(run)]
        except Failure:
            raise Failure("invalid_checkpoint", stage="application") from None
        if any(
            not isinstance(row, list)
            or len(row) != 3
            or row[0] != n
            or type(row[0]) is not int
            or type(row[1]) is not int
            or (row[2] is not None and type(row[2]) is not int)
            for n, row in enumerate(effects, 1)
        ):
            raise Failure("invalid_checkpoint", stage="application")
        return effects

    def verify(self, run: str, expected: list) -> None:
        # Compare the actual keys and canonical results, including the prior prefix.
        if b"[" + b",".join(self._rows(run)) + b"]" != encode(expected):
            raise Failure("invalid_checkpoint", stage="application")

    def deliveries(self, run: str) -> list:
        records = self.db.execute("select * from observations where run=? order by n", (run,))
        return [{**dict(row), "input": decode(row["input"])} for row in records]

    def record(
        self, run: str, delivery: dict, received: int, previous: int, expected: list
    ) -> None:
        fresh = expected[previous:]
        incoming = delivery["history"] + delivery["live"]
        old = {r["n"]: r["input"] for r in self.deliveries(run)}
        if any(r[0] in old and old[r[0]] != r for r in incoming):
            raise Failure("conflict", stage="redelivery")
        # Record a valid received suffix even if a gap holds application.
        # A historical effect without a receipt stays unmeasured on replay.
        new = {r[0]: r for r in incoming if r[0] > previous and r[0] not in old}
        with self.db:
            self.db.executemany(
                "insert into observations(run,n,input,delivered_ns) values(?,?,?,?)",
                ((run, n, encode(r), received) for n, r in new.items()),
            )
            self.db.executemany(
                "insert into applied values(?,?,?)", ((run, r[0], encode(r)) for r in fresh)
            )
            if new or fresh:
                self.verify(run, expected)
        if fresh:
            observed = time.time_ns()
            with self.db:
                self.db.execute(
                    "update observations set applied_ns=? where run=? and n between ? and ?",
                    (observed, run, fresh[0][0], fresh[-1][0]),
                )
                # This is the last local write before ACK. A missing time is
                # unmeasured, but no side effect may invalidate an applied row.
                self.verify(run, expected)
