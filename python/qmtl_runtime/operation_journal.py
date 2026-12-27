"""Bind provisional kernel calls to the exact pre-transition state in one recording."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .checkpoint import broken
from .invocations import Accepted, Expected, Pending
from .recording import fingerprint, graph
from .transport import Failure, decode, encode

DDL = """
create table if not exists paper_invocations(
 run text primary key references paper_jobs(run),
 position integer not null, waiting blob not null, proof text not null
) without rowid;
"""


@dataclass(frozen=True, slots=True)
class Dispatch:
    run: str
    digest: str
    program: str
    source: str
    scope: str
    builds: dict[bytes, str]

    @classmethod
    def for_job(cls, run, digest, plan):
        strategy = plan["strategy"]
        slot = "target" if strategy["decision"]["op"] == "on_close@1" else "buy"
        return cls(
            run,
            digest,
            graph(plan),
            plan["input"],
            f"{strategy['markets'][0]}.{slot}",
            {encode(x["semantic"]): x["build"] for x in plan["operations"]},
        )

    def requests(self, n, prior, row, *, binding: type[Expected] = Pending):
        calls = row.get("calls", [])
        if not calls:
            return ()
        event = row["event"]
        at = event["at"][2]
        # A call is pinned to the previous committed version, including when
        # several invocations contribute to one simultaneous state update.
        state = prior["private"]["version"] if prior else 0
        cut = {
            "event": event.get("seq", n),
            "position": n,
            "state": state,
            "input": self.source,
            "lineage": fingerprint([self.digest, n, prior, event, row["positions"]]),
        }
        pending = []
        for index, call in enumerate(calls):
            semantic = call["operation"]
            build = self.builds.get(encode(semantic))
            if build is None:
                raise broken()
            args = call["arguments"]
            key = fingerprint([self.digest, index, build, cut, semantic, args])
            pending.append(
                binding.read(
                    dict(
                        key=key,
                        run=self.run,
                        program=self.program,
                        build=build,
                        operation=semantic,
                        cut=cut,
                        arguments=args,
                        scope=self.scope,
                        opened=at,
                        deadline=at + 5,
                    )
                )
            )
        return tuple(pending)


def checked_recording(plan, run, rows):
    """Validate and bind all provisional calls before committing a whole campaign."""
    if not plan.get("operations"):
        if any(row.get("calls") for row in rows):
            raise broken()
        return rows
    job = Dispatch.for_job(run, fingerprint([run, plan]), plan)
    checked = []
    prior = None
    for n, row in enumerate(rows, 1):
        pending = job.requests(n, prior, row)
        if pending:
            row = dict(row, calls=match(pending, replies(pending, row["calls"])))
        checked.append(row)
        prior = row
    return checked


def recorded(row):
    """Drop owner-only evidence when comparing a fresh replay of the same prefix."""
    if "calls" not in row:
        return row
    return dict(
        row, calls=[{k: c[k] for k in ("operation", "arguments", "result")} for c in row["calls"]]
    )


def replies(pending, calls):
    """The closed recording executor has zero *virtual* delay, independent of host load."""
    for p, c in zip(pending, calls, strict=True):
        yield {**decode(p.request), **c, "received": c.get("received", p.opened)}


def match(pending, messages):
    states = {p.key: p for p in pending}
    for message in messages:
        key = message.get("key") if isinstance(message, dict) else None
        if isinstance(key, str) and key in states:
            states[key] = states[key].receive(message)
    if len(states) != len(pending) or any(not isinstance(p, Accepted) for p in states.values()):
        raise Failure("recovery_required", stage="operation")
    return [state.evidence() for state in states.values()]


def payload(pending):
    return b"[" + b",".join(p.request for p in pending) + b"]"


class Journal:
    """The marker and the row that consumes it are changed in the same transaction."""

    def __init__(self, db: sqlite3.Connection, job: Dispatch):
        self.db, self.job = db, job

    def mark(self, n, waiting=b"[]", *, initial=False):
        proof = fingerprint([self.job.digest, n, decode(waiting)])
        if initial:
            self.db.execute(
                "insert into paper_invocations values(?,?,?,?)", (self.job.run, n, waiting, proof)
            )
        elif (
            self.db.execute(
                "update paper_invocations set position=?,waiting=?,proof=? where run=?",
                (n, waiting, proof, self.job.run),
            ).rowcount
            != 1
        ):
            raise broken()

    def verify(self, rows, complete):
        try:
            previous = None
            for n, row in enumerate(rows, 1):
                expected = self.job.requests(n, previous, row, binding=Expected)
                if expected:
                    # The committed list is in first-demand order. Rebuild
                    # each key from the prior cut instead of inventing a full
                    # network response from the very data being verified.
                    if len({p.key for p in expected}) != len(expected) or not all(
                        p.verifies(c) for p, c in zip(expected, row["calls"], strict=True)
                    ):
                        raise broken()
                previous = row
            marker = self.db.execute(
                "select position,waiting,proof from paper_invocations where run=?", (self.job.run,)
            ).fetchone()
            if marker is None:
                raise broken()
            n, waiting, proof = marker
            if n != len(rows) or type(waiting) is not bytes:
                raise broken()
            requests = decode(waiting)
            if proof != fingerprint([self.job.digest, n, requests]):
                raise broken()
            if not isinstance(requests, list) or (complete and requests):
                raise broken()
            for request in requests:
                Expected.read(request)
                if request["run"] != self.job.run or request["cut"]["position"] != n + 1:
                    raise broken()
            return waiting
        except (TypeError, KeyError, IndexError, ValueError, Failure):
            raise broken() from None

    def propose(self, n, prior, row, waiting):
        pending = self.job.requests(n, prior, row)
        expected = payload(pending)
        if waiting != b"[]" and waiting != expected:
            raise broken()
        if pending and waiting == b"[]":
            with self.db:
                self.mark(n - 1, expected)
        return pending
