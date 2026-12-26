"""Join confirmed studies across the Gateway and DAG owner without sharing storage."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
import re
import sqlite3

from .receipts import Key, Receipts
from .recording import fingerprint
from .transport import Failure, decode, identifier

PARENT = {"forecast": ("model", "fit"), "grade": ("prediction", "forecast")}


def recovery() -> Failure:
    return Failure("recovery_required", stage="research_journal")


def study_binding(project: str, submission: dict) -> dict:
    identity = {k: identifier(submission[k]) for k in ("subject", "world", "run", "artifact")}
    return dict(**identity, project=project, plan=submission["plan"])


@contextmanager
def append(db: sqlite3.Connection, *, rows: int) -> Iterator[None]:
    """These owner transactions only INSERT new rows on a single connection."""
    with db:
        before = db.total_changes
        yield
        # The caller reads back the exact new rows. Additional changes, including
        # a trigger modifying a parent, would invalidate the evidence it used.
        if db.total_changes - before != rows:
            raise recovery()


def confirmed_digest(db: sqlite3.Connection, run: str) -> str | None:
    row = db.execute("select digest from research_reports where run=?", (run,)).fetchone()
    if row is None:
        return None
    if not isinstance(row[0], str) or not re.fullmatch("[0-9a-f]{64}", row[0]):
        raise recovery()
    return row[0]


def combine(checks: Iterable[str]) -> str | None:
    """Oldest first. A single result keeps its existing confirmation."""
    digests = tuple(checks)
    if not digests:
        return None
    return digests[0] if len(digests) == 1 else fingerprint(digests)


def previous(receipts: Receipts, subject: str, plan: dict) -> str | None:
    """Walk only this reader's accepted chain, at most forecast then fit.

    An unknown or foreign reference provides no evidence. The DAG owner can
    still distinguish it from an intact same-reader result missing this side.
    """
    checks = []
    while plan["kind"] in PARENT:
        key, required = PARENT[plan["kind"]]
        run = plan[key]["run"]
        try:
            receipt = receipts.find(subject, Key.RUN, run)
            if receipt is None:
                return None
            identity = decode(receipt.identity)
            if identity["world"] != "research" or identity["action"] != required:
                return None
            plan = identity["plan"]
            if plan["kind"] != required:
                raise recovery()
            known = confirmed_digest(receipts.db, run)
            if known is None:
                raise recovery()
            checks.append(known)
        except (Failure, KeyError, TypeError, sqlite3.Error):
            raise recovery() from None
    return combine(reversed(checks))
