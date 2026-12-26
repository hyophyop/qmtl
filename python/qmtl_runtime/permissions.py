"""World-owned read access. A decision and its current projection must agree."""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3

from .transport import Failure, identifier

POLICY = """create table if not exists policy (
    subject text primary key, can_read integer not null, version integer not null
)"""
DECISIONS = """create table if not exists read_decisions (
    subject text not null, can_read integer not null check(can_read in (0,1)),
    version integer not null check(typeof(version)='integer' and version>1),
    primary key(subject,version)
) without rowid"""
# Both reads share a snapshot. Missing either side is different from a new subject.
CURRENT = """
    with latest as (
        select can_read,version from read_decisions where subject=?1 order by version desc limit 1
    )
    select can_read,version from policy where subject=?1
    union all select can_read,version from latest
"""


def incomplete() -> Failure:
    return Failure("recovery_required", stage="policy")


@dataclass(frozen=True, slots=True)
class Access:
    read: bool
    version: int

    def __post_init__(self) -> None:
        if (
            type(self.read) is not bool
            or type(self.version) is not int
            or not 1 <= self.version < 2**63
            or (self.version == 1 and not self.read)
        ):
            raise incomplete()

    def change(self, enabled: bool) -> Access:
        if type(enabled) is not bool:
            raise Failure("invalid_input", stage="policy")
        return self if self.read == enabled else Access(enabled, self.version + 1)

    def wire(self) -> dict:
        return {"read": self.read, "version": self.version}

    @classmethod
    def stored(cls, flag, version) -> Access:
        if type(flag) is not int or flag not in (0, 1) or version == 1:
            raise incomplete()
        return cls(bool(flag), version)


INITIAL = Access(True, 1)


def reconcile(rows) -> Access:
    if not rows:
        return INITIAL
    if len(rows) != 2:
        raise incomplete()
    current, decided = (Access.stored(*row) for row in rows)
    if current != decided:
        raise incomplete()
    return current


def admitted(grant: dict) -> Access:
    access = Access(grant.get("read"), grant.get("version"))
    if not access.read:
        raise Failure("read_revoked", stage="admit")
    return access


def require_current(before: Access, grant: dict) -> None:
    if admitted(grant) != before:
        raise Failure("permission_changed", stage="policy")


class Permissions:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def current(self, subject: str) -> Access:
        try:
            return reconcile(self.db.execute(CURRENT, (subject,)).fetchall())
        except sqlite3.Error as exc:
            raise incomplete() from exc

    def _confirm(self, subject: str, proposed: Access) -> None:
        self.db.execute(
            "insert into read_decisions values(?,?,?)", (subject, proposed.read, proposed.version)
        )
        if self.current(subject) != proposed:
            raise incomplete()

    def change(self, subject: str, enabled: bool) -> Access:
        before = self.current(subject)
        proposed = before.change(enabled)
        if before == proposed:
            return before
        try:
            with self.db:
                self.db.execute(
                    """insert into policy values(?,?,?) on conflict(subject) do update
                       set can_read=excluded.can_read, version=excluded.version
                       where version=?""",
                    (subject, proposed.read, proposed.version, before.version),
                )
                self._confirm(subject, proposed)
        except sqlite3.Error as exc:
            raise incomplete() from exc
        return proposed

    def import_previous(self) -> None:
        """Inside the schema upgrade transaction only. Never repair from a damaged head."""
        for subject, flag, version in self.db.execute(
            "select subject,can_read,version from policy"
        ):
            try:
                key = identifier(subject)
            except Failure as exc:
                raise incomplete() from exc
            self._confirm(key, Access.stored(flag, version))


def initialize(db: sqlite3.Connection, *, migrating: bool) -> None:
    db.execute(POLICY)
    db.execute(DECISIONS)
    if migrating:
        Permissions(db).import_previous()
