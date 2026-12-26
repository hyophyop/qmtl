"""One authority and one durable journal per service state directory."""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
from pathlib import Path
import sqlite3

from .config import Settings
from .transport import Failure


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
                db.execute(
                    "insert or ignore into identity values(1,?,?,1)", (settings.role, settings.project)
                )
                saved = tuple(db.execute("select role,project,schema_no from identity").fetchone())
                if saved != (settings.role, settings.project, 1):
                    raise Failure("configuration_mismatch", stage="journal")
            yield db
        finally:
            db.close()
