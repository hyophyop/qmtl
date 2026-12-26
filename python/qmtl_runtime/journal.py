"""One authority and one durable journal per service state directory."""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
from pathlib import Path
import sqlite3

from . import campaign_store, permissions, receipts
from .config import Settings
from .transport import Failure

ACCEPTANCE_SCHEMA = 6
PERMISSION_SCHEMA = 7
OPERATOR_SCHEMA = 8
SCHEMA = OPERATOR_SCHEMA
READABLE_SCHEMAS = frozenset(range(1, SCHEMA + 1))


@contextmanager
def exclusive(path: Path):
    # Process-lifetime lease. Keep the inode so two openers cannot lock
    # different files across close/restart. No liveness inference from a PID.
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Failure("project_busy", stage="owner") from None
        yield


@contextmanager
def journal(settings: Settings):
    with exclusive(settings.root / "state.lock"):
        db = sqlite3.connect(settings.root / "state.sqlite", timeout=2)
        try:
            db.row_factory = sqlite3.Row
            db.execute("pragma journal_mode=wal")
            db.execute("pragma synchronous=full")
            db.execute("pragma foreign_keys=on")
            with db:
                db.execute(
                    "create table if not exists identity (id integer primary key check(id=1), "
                    "role text, project text, schema_no integer)"
                )
                created = db.execute(
                    "insert or ignore into identity values(1,?,?,?)",
                    (settings.role, settings.project, SCHEMA),
                )
                saved = tuple(db.execute("select role,project,schema_no from identity").fetchone())
                if saved[:2] == (settings.role, settings.project) and saved[2] in READABLE_SCHEMAS - {
                    SCHEMA
                }:
                    # Forward-only, additive metadata. An old binary must not
                    # reopen this path and publish without checking ownership.
                    db.execute("update identity set schema_no=? where id=1", (SCHEMA,))
                elif saved != (settings.role, settings.project, SCHEMA):
                    raise Failure("configuration_mismatch", stage="journal")
                if settings.role == "gateway":
                    receipts.initialize(db, settings.project, migrating=saved[2] < ACCEPTANCE_SCHEMA)
                elif settings.role == "world":
                    permissions.initialize(db, migrating=saved[2] < PERMISSION_SCHEMA)
                    campaign_store.initialize(
                        db, create_index=created.rowcount == 1 or saved[2] < OPERATOR_SCHEMA
                    )
            yield db
        finally:
            db.close()
