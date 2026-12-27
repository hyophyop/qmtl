"""Offline checkpoint and fenced relocation of one research project.

All four journals are authoritative. QuestDB is repopulated from the event log.
A snapshot alone cannot demonstrate freshness or confer ownership.
"""

from __future__ import annotations

from contextlib import ExitStack, closing, contextmanager
import hashlib
from pathlib import Path
import sqlite3

from .catalog import manifest as recording_manifest
from .config import SERVICES
from .deployment import Project
from .journal import SCHEMA, exclusive
from .layout import StorageLayout, available_root, persist, read_private, verify_journal
from .transport import Failure, encode


@contextmanager
def offline(root: Path, *, retired=False):
    if not (root / "identity.json").is_file() or not (root / "inventory.json").is_file():
        raise Failure("missing_journal", stage="project")
    with ExitStack() as stack:
        stack.enter_context(exclusive(root / "project.lock"))
        if not retired:
            available_root(root)
        identity = Project.open(root)
        layout = StorageLayout.open(root, identity.project)
        for role in SERVICES:
            stack.enter_context(exclusive(layout.data / role / "state.lock"))
        yield layout


def checkpoint(source: Path, project: str, destination: Path | None = None) -> dict:
    """Compare SQLite content including schema and row values, independent of WAL paging."""
    result = {}
    for role in SERVICES:
        path = source / role / "state.sqlite"
        verify_journal(path, role, project, schema=SCHEMA)
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                if (
                    db.execute("pragma quick_check").fetchall() != [("ok",)]
                    or db.execute("pragma foreign_key_check").fetchone()
                ):
                    raise Failure("invalid_checkpoint", stage=role)
                digest = hashlib.sha256()
                for line in db.iterdump():
                    digest.update(line.encode() + b"\n")
                result[role] = digest.hexdigest()
                if destination is not None:
                    target = destination / role / "state.sqlite"
                    target.parent.mkdir(mode=0o700)
                    with closing(sqlite3.connect(target)) as output:
                        db.backup(output)
        except sqlite3.Error:
            raise Failure("invalid_checkpoint", stage=role) from None
    # Preserve reader restrictions together with the journals that refer to them.
    catalog = recording_manifest(source / "gateway")
    if catalog is not None:
        result["recordings"] = hashlib.sha256(encode(catalog)).hexdigest()
        if destination is not None:
            persist(destination / "gateway" / "recordings.json", catalog)
    return {"project": project, "schema": SCHEMA, "journals": result}


def fresh(path: Path, *others: Path):
    if path.exists() or any(path.is_relative_to(d) or d.is_relative_to(path) for d in others):
        raise Failure("invalid_configuration", stage="new_directories")


def backup(root: Path, to: Path) -> dict:
    root, to = root.resolve(), to.resolve()
    with offline(root) as layout:
        fresh(to, root, layout.data)
        to.mkdir(mode=0o700, parents=True)
        persist(to / "preparing.json", {"action": "backup"})
        manifest = checkpoint(layout.data, layout.project, to)
        if manifest != checkpoint(to, layout.project):
            raise Failure("invalid_checkpoint", stage="backup")
        persist(to / "snapshot.json", manifest)
        (to / "preparing.json").unlink()
        return manifest


def check_snapshot(layout: StorageLayout, snapshot: Path) -> dict:
    saved = read_private(snapshot / "snapshot.json", {"project", "schema", "journals"})
    if (snapshot / "preparing.json").exists() or saved != checkpoint(snapshot, layout.project):
        raise Failure("invalid_checkpoint", stage="snapshot")
    if saved != checkpoint(layout.data, layout.project):
        raise Failure("stale_snapshot", stage="relocate")
    return saved


def relocate(root: Path, snapshot: Path, to: Path) -> dict:
    """Old authority retires durably before activation. An interrupted cutover can be resumed."""
    root, snapshot, to = root.resolve(), snapshot.resolve(), to.resolve()
    with offline(root, retired=True) as layout:
        manifest = check_snapshot(layout, snapshot)
        transition = {
            "from": str(root),
            "to": str(to),
            "snapshot": hashlib.sha256(encode(manifest)).hexdigest(),
        }
        retired = root / "retired.json"
        pending = to / "preparing.json"
        if retired.exists():
            if read_private(retired, set(transition)) != transition or not pending.exists():
                raise Failure("ownership_lost", stage="relocate")
        elif not to.exists():
            fresh(to, root, snapshot, layout.data)
            to.mkdir(mode=0o700, parents=True)
            persist(pending, transition)
        if read_private(pending, set(transition)) != transition:
            raise Failure("ownership_lost", stage="relocate")
        with exclusive(to / "project.lock"):
            if not retired.exists():
                # Never reuse project, service or operator credentials at the new address.
                if not (to / "identity.json").exists():
                    Project.create(to, layout.project)
                checkpoint(snapshot, layout.project, to)
            if Project.open(to).project != layout.project or checkpoint(to, layout.project) != manifest:
                raise Failure("invalid_checkpoint", stage="relocate")
            persist(to / "origin.json", transition)
            persist(retired, transition)
            pending.unlink()
            return {"project": layout.project, "target": str(to), "prior": "retired", "trade": False}
