"""Only locally verified, subject-scoped recipes are eligible for execution."""

from __future__ import annotations

import sqlite3

from .operation_rules import Shape, Spec, fail, used
from .transport import Failure, decode, encode, fields

_BUILTINS = (
    Spec("desk.half_edge", 1, Shape.FLOOR, 2),
    Spec("desk.confirm_bid", 1, Shape.CONFIRM, 1),
)


class Catalog:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.execute("""create table if not exists operation_builds(
        subject text not null, name text not null, version integer not null,
        binding blob not null, primary key(subject,name,version)) without rowid""")

    def _load(self, subject, key):
        for built in _BUILTINS:
            if key == built.key:
                return built
        row = self.db.execute(
            "select binding from operation_builds where subject=? and name=? and version=?",
            (subject, *key),
        ).fetchone()
        if row is None:
            return None
        try:
            item = Spec.read(decode(row[0])["semantic"])
            if item.key == key and row[0] == encode(item.binding()):
                return item
        except (KeyError, TypeError, Failure, ValueError):
            pass
        fail("recovery_required", "registry")

    def entries(self, subject):
        keys = self.db.execute(
            "select name,version from operation_builds where subject=? order by name,version",
            (subject,),
        )
        return [op.binding() for op in (*_BUILTINS, *(self._load(subject, tuple(k)) for k in keys))]

    def register(self, subject, package):
        data = fields(package, {"semantic", "checks"})
        item = Spec.read(data["semantic"])
        if encode(data["checks"]) != encode(item.vectors()):
            fail("verification_failed", item.port)
        binding = item.binding()
        with self.db:
            found = self._load(subject, item.key)
            if found is None:
                self.db.execute(
                    "insert into operation_builds values (?,?,?,?)",
                    (subject, *item.key, encode(binding)),
                )
            elif found != item:
                fail("conflicting_registration", item.port)
        return binding

    def require(self, subject, plan):
        if not plan.get("operations"):
            return
        for item in used(plan["strategy"]):
            if self._load(subject, item.key) != item:
                fail("no_artifact", item.port)
