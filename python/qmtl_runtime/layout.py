"""Operator-owned placement of the existing service journals, artifact and history.

The local and distributed launchers read the same private layout. A missing
volume or a mismatched project must not turn into an empty replacement store.
"""

from __future__ import annotations
from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import stat

from .config import COMPONENTS, SERVICES
from .journal import READABLE_SCHEMAS, SCHEMA, exclusive
from .transport import Failure, decode, encode, fields, identifier


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _sync_folder(folder: Path):
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def _staged(path: Path, permissions: int):
    """Finish bytes and permissions before publishing either kind of file."""
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(8)}.partial")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            yield tmp, out
            out.flush()
            os.fchmod(out.fileno(), permissions)
            os.fsync(out.fileno())
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def persist(path: Path, value: dict):
    with _staged(path, 0o600) as (tmp, out):
        out.write(encode(value))
    try:
        os.replace(tmp, path)
        _sync_folder(path.parent)
    finally:
        tmp.unlink(missing_ok=True)


def _retain_binary(source: Path, dest: Path, fingerprint: str):
    # The project lease covers provisioning and startup. A previous owner
    # killed during the copy may have left a private, unpublished sibling.
    for pending in dest.parent.glob(f".{dest.name}." + "[0-9a-f]" * 16 + ".partial"):
        if pending.is_file() and not pending.is_symlink():
            pending.unlink()
    if not dest.exists() and not dest.is_symlink():
        with source.open("rb") as src, _staged(dest, 0o500) as (tmp, out):
            shutil.copyfileobj(src, out)
        try:
            if digest(tmp) != fingerprint:
                raise Failure("configuration_mismatch", stage="artifact")
            # Unlike mutable metadata a retained executable is immutable.
            # Link into an absent slot and validate a concurrent publication.
            try:
                os.link(tmp, dest)
            except FileExistsError:
                pass
        finally:
            tmp.unlink(missing_ok=True)
        _sync_folder(dest.parent)
    if (
        dest.is_symlink()
        or not dest.is_file()
        or stat.S_IMODE(dest.stat().st_mode) != 0o500
        or digest(dest) != fingerprint
    ):
        raise Failure("configuration_mismatch", stage="artifact")


def read_private(path: Path, keys: set[str]) -> dict:
    if not path.is_file() or path.is_symlink() or path.stat().st_mode & 0o077:
        raise Failure("invalid_configuration", stage="private_file")
    return fields(decode(path.read_bytes()), keys)


def verify_journal(path: Path, role: str, project: str, *, schema: int | None = None) -> int:
    if not path.is_file() or path.is_symlink():
        raise Failure("missing_journal", stage=role)
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("select role,project,schema_no from identity where id=1").fetchone()
            if (
                not row
                or row[:2] != (role, project)
                or row[2] not in ({schema} if schema else READABLE_SCHEMAS)
            ):
                raise Failure("configuration_mismatch", stage=role)
            return row[2]
    except sqlite3.Error:
        raise Failure("invalid_checkpoint", stage=role) from None


def available_root(root: Path):
    if any(
        (root / name).exists()
        for name in ("retired.json", "snapshot.json", "preparing.json", "volume.json")
    ):
        raise Failure("ownership_lost", stage="project")
    if not (root / "identity.json").exists() and (
        (root / "inventory.json").exists()
        or (root / "layout.json").exists()
        or any((root / k / "state.sqlite").exists() for k in SERVICES)
    ):
        raise Failure("missing_journal", stage="identity")


@dataclass(frozen=True, slots=True)
class StorageLayout:
    root: Path
    data: Path
    project: str

    @classmethod
    def open(cls, root: Path, project: str) -> StorageLayout:
        profile = root / "layout.json"
        manifest = root / "inventory.json"
        saved = (
            read_private(
                manifest,
                {
                    "project",
                    "mode",
                    "order",
                    "endpoints",
                    "storage",
                    "artifact",
                    "schema",
                    "retention",
                    "feed",
                    "data",
                },
            )
            if manifest.exists()
            else None
        )
        if profile.exists():
            layout = read_private(profile, {"data", "project"})
            if not isinstance(layout["data"], str) or not Path(layout["data"]).is_absolute():
                raise Failure("invalid_configuration", stage="storage")
            data = Path(layout["data"])
            volume = data / "volume.json"
            if not volume.exists() or data.resolve() != data:
                raise Failure("missing_journal", stage="volume")
            if layout["project"] != project or read_private(volume, {"root", "project"}) != {
                "root": str(root),
                "project": project,
            }:
                raise Failure("configuration_mismatch", stage="volume")
        else:
            data = root
        if saved and (saved["project"] != project or saved["data"] != str(data)):
            raise Failure("configuration_mismatch", stage="storage")
        moved = root / "origin.json"
        if moved.exists() and read_private(moved, {"from", "to", "snapshot"})["to"] != str(root):
            raise Failure("ownership_lost", stage="volume")
        # The first launcher did not have inventory.json. If a Gateway has
        # accepted work, its original dependencies must all be present.
        initialized = bool(saved or moved.exists() or (data / "gateway/state.sqlite").exists())
        # During a forward migration the old manifest remains until every role
        # has opened. A completed migration must never accept a downgraded journal.
        minimum = 1
        if saved:
            schema = fields(saved["schema"], {"journal", "event", "questdb"})
            minimum = schema["journal"]
            if type(minimum) is not int or minimum not in READABLE_SCHEMAS:
                raise Failure("configuration_mismatch", stage="schema")
        for role in SERVICES:
            journal = data / role / "state.sqlite"
            if initialized or journal.exists():
                if verify_journal(journal, role, project) < minimum:
                    raise Failure("configuration_mismatch", stage="schema")
        return cls(root, data, identifier(project))

    def kernel(self, source: Path) -> Path:
        if self.root == self.data:
            return source
        fingerprint = digest(source)
        artifacts = self.data / "artifacts"
        dest = artifacts / fingerprint / "qmtl-kernel"
        if artifacts.is_symlink() or dest.parent.is_symlink():
            raise Failure("configuration_mismatch", stage="artifact")
        dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        _retain_binary(source, dest, fingerprint)
        return dest

    def retain(self, mode, feed, addresses, kernel, artifact):
        inventory = {
            "project": self.project,
            "mode": mode,
            "feed": feed,
            "order": list(COMPONENTS),
            "endpoints": {k: v.url() for k, v in addresses.items()},
            "data": str(self.data),
            "storage": {
                k: str(self.data / k / ("db" if k == "questdb" else "state.sqlite")) for k in COMPONENTS
            },
            "artifact": {"service": artifact, "kernel": str(kernel), "sha256": digest(kernel)},
            "schema": {"journal": SCHEMA, "questdb": "qmtl_quotes_v1", "event": 1},
            "retention": "retained_directory",
        }
        persist(self.root / "inventory.json", inventory)


def provision(root: Path, data: Path, open_project) -> dict:
    root, data = root.resolve(), data.resolve()
    if root.is_relative_to(data) or data.is_relative_to(root) or root.exists() or data.exists():
        raise Failure("invalid_configuration", stage="new_directories")
    root.mkdir(mode=0o700, parents=True)
    with exclusive(root / "project.lock"):
        persist(root / "preparing.json", {"action": "provision"})
        project = open_project(root)
        data.mkdir(mode=0o700, parents=True)
        persist(data / "volume.json", {"project": project.project, "root": str(root)})
        persist(root / "layout.json", {"data": str(data), "project": project.project})
        (root / "preparing.json").unlink()
        return {"project": project.project, "storage": "dedicated", "data": str(data)}
