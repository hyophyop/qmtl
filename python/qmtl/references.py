"""Private request references shared with the Rust SDK on the same host.

Each file is SHA-256 hex, LF and the exact following UTF-8 JSON bytes. The hash
checks torn or damaged data. It is not a grant or a substitute for a lookup.
"""

from __future__ import annotations

import os
import re
import secrets
import stat
from hashlib import sha256
from pathlib import Path

from qmtl_runtime.transport import LIMIT, Failure, decode, encode, fields, identifier

DIGEST = re.compile("[a-f0-9]{64}")


def fingerprint(value):
    return sha256(encode(value)).hexdigest()


def identity(scope, plan, binding):
    return fingerprint(
        [scope, dict(world="paper", action=plan["kind"], plan=plan, binding=binding)]
    )


def digest(value):
    if not isinstance(value, str) or not DIGEST.fullmatch(value):
        raise Failure("invalid_response", stage="reference")
    return value


def _sync(folder: Path):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _folder(root: Path, scope: str, create: bool):
    path = root / f".qmtl-requests-{digest(scope)}"
    if create:
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
    try:
        info = path.lstat()
    except FileNotFoundError:
        if not create:
            return None
        raise
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
        raise Failure("reference_unavailable", stage="reference")
    if create:
        _sync(root)
    return path


def _filename(request_id: str):
    return identifier(request_id).encode().hex() + ".qref"


def _load(path: Path, project: str, scope: str):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_mode & 0o077
            or info.st_uid != os.getuid()
            or info.st_size > LIMIT + 65
        ):
            raise Failure("reference_unavailable", stage="reference")
        checksum, _, body = source.read(LIMIT + 66).partition(b"\n")
    if checksum != sha256(body).hexdigest().encode():
        raise Failure("recovery_required", stage="reference")
    row = fields(
        decode(body),
        {
            "schema",
            "project",
            "world",
            "scope",
            "request_id",
            "identity",
            "confirmation",
            "dag",
            "binding",
            "plan",
            "build",
            "read_version",
        },
    )
    if (
        type(row["schema"]) is not int
        or row["schema"] != 1
        or row["project"] != project
        or row["world"] != "paper"
        or row["scope"] != scope
        or not isinstance(row["dag"], dict)
        or not isinstance(row["plan"], dict)
        or not isinstance(row["binding"], dict)
        or not row["plan"].get("kind")
        or row["plan"]["kind"] != row["dag"].get("kind")
        or type(row["read_version"]) is not int
        or row["read_version"] < 1
        or not identifier(row["build"])
        or row["identity"] != identity(scope, row["plan"], row["binding"])
        or _filename(row["request_id"]) != path.name
    ):
        raise Failure("recovery_required", stage="reference")
    digest(row["confirmation"])
    return row


def _match(saved: str, actual: str) -> None:
    if saved != actual:
        raise Failure("request_conflict", stage="reference")


def verify(root: Path, project: str, scope: str, receipt: dict) -> None:
    """A different device may know the key without holding a local copy."""
    try:
        folder = _folder(root, scope, False)
        if folder is None:
            return
        saved = _load(folder / _filename(receipt["request_id"]), project, scope)
    except FileNotFoundError:
        return
    except (Failure, OSError, ValueError):
        raise Failure("recovery_required", stage="reference") from None
    _match(saved["identity"], identity(scope, receipt["plan"], receipt["binding"]))


def requests(root: Path, project: str, scope: str) -> tuple[str, ...]:
    try:
        folder = _folder(root, scope, False)
        if folder is None:
            return ()
        return tuple(
            sorted(
                _load(path, project, scope)["request_id"]
                for path in folder.iterdir()
                if path.name.endswith(".qref")
            )
        )
    except (Failure, OSError, ValueError):
        raise Failure("recovery_required", stage="reference") from None


def keep(
    root: Path, project: str, inspection: dict, request_id: str, dag: dict, *, automatic: bool
):
    scope = digest(inspection["scope"])
    row = dict(
        schema=1,
        project=project,
        world="paper",
        scope=scope,
        request_id=request_id,
        identity=digest(inspection["identity"]),
        confirmation=digest(inspection["confirmation"]),
        dag=dag,
        plan=inspection["plan"],
        binding=inspection["binding"],
        build=identifier(inspection["build"]),
        read_version=inspection["read_version"],
    )
    try:
        body = encode(row)
        folder = _folder(root, scope, True)
        target = folder / _filename(request_id)
        temp = folder / ("." + secrets.token_hex(16) + ".partial")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(sha256(body).hexdigest().encode() + b"\n" + body)
                out.flush()
                os.fsync(out.fileno())
            try:
                os.link(temp, target)
            except FileExistsError:
                previous = _load(target, project, scope)
                _match(previous["identity"], row["identity"])
        finally:
            temp.unlink(missing_ok=True)
        _sync(folder)
    except (Failure, OSError, ValueError) as exc:
        if isinstance(exc, Failure) and exc.code in ("request_conflict", "recovery_required"):
            raise
        code = "request_id_required" if automatic else "reference_unavailable"
        raise Failure(code, stage="reference") from None
