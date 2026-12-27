"""Only locally verified, subject-scoped recipes are eligible for execution."""

from __future__ import annotations

import sqlite3

from .operation_rules import Shape, Spec, fail, used
from .transport import Failure, decode, encode, fields

_BUILTINS = (
    Spec("desk.half_edge", 1, Shape.FLOOR, 2),
    Spec("desk.confirm_bid", 1, Shape.CONFIRM, 1),
)


def _verified(key, raw):
    try:
        if isinstance(raw, bytes):
            item = Spec.read(decode(raw)["semantic"])
            if item.key == key and raw == encode(item.binding()):
                return item
    except (KeyError, TypeError, Failure):
        pass
    fail("recovery_required", "registry")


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
        return None if row is None else _verified(key, row[0])

    def entries(self, subject):
        rows = self.db.execute(
            "select name,version,binding from operation_builds where subject=? order by name,version",
            (subject,),
        )
        return [x.binding() for x in _BUILTINS] + [
            _verified((name, version), raw).binding() for name, version, raw in rows
        ]

    def register(self, subject, package):
        data = fields(package, {"semantic", "checks"})
        item = Spec.read(data["semantic"])
        if encode(data["checks"]) != encode(item.vectors()):
            fail("verification_failed", item.port)
        binding = item.binding()
        with self.db:
            if all(b.key != item.key for b in _BUILTINS):
                self.db.execute(
                    "insert into operation_builds values(?,?,?,?) on conflict(subject,name,version) do nothing",
                    (subject, *item.key, encode(binding)),
                )
            if self._load(subject, item.key) != item:
                fail("conflicting_registration", item.port)
        return binding

    def require(self, subject, plan):
        if not plan.get("operations"):
            return
        for item in used(plan["strategy"]):
            if self._load(subject, item.key) != item:
                fail("no_artifact", item.port)
