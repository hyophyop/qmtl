"""Opt-in local failure rehearsal. Never reachable through the Gateway."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import socket
import stat
import time

from .config import COMPONENTS
from .deployment import Deployment
from .transport import Failure, LIMIT, decode, encode, fields, identifier


def _request(owner: Deployment, body: dict) -> dict:
    if isinstance(body, dict) and body.get("op") in ("review", "portfolio"):
        return owner.operate("world", body)
    fields(
        body,
        {"op"},
        {
            "service",
            "fault",
            "read",
            "request_id",
            "feed",
            "n",
            "offset",
            "generation",
            "paused",
            "rule",
            "sample",
            "stage",
        },
    )
    op = identifier(body["op"])
    if op == "status":
        return {
            "owned": list(owner.owned),
            "children": {k: p.pid for k, p in owner.children.items()},
            "ports": {k: a.port for k, a in owner.addresses.items()},
        }
    if op in ("stop", "crash", "start"):
        fields(body, {"op", "service"})
        service = identifier(body["service"])
        if service not in COMPONENTS:
            raise Failure("invalid_input", stage="rehearsal")
        if op == "start":
            owner.start(service)
        else:
            owner.stop(service, crash=op == "crash")
        return {"owned": list(owner.owned)}
    if op == "lose_response":
        fields(body, {"op"}, {"request_id", "fault"})
        return owner.operate("gateway", body)
    if op == "policy_check":
        fields(body, {"op", "rule", "sample"})
        return owner.operate("world", body)
    if op == "permission":
        fields(body, {"op", "read"})
        return owner.operate("world", {**body, "subject": "researcher"})
    if op == "hold_stage":
        fields(body, {"op", "service", "stage"})
        if body["service"] not in ("gateway", "dag"):
            raise Failure("forbidden", stage="rehearsal")
        return owner.operate(body["service"], {"op": op, "stage": body["stage"]})
    if op == "pause_ack":
        return owner.operate("dag", body)
    if op in ("inspect", "interrupt", "append", "transfer"):
        return owner.operate("events", body)
    raise Failure("forbidden", stage="rehearsal")


@contextmanager
def listener(path: Path | None):
    if path is None:
        yield None
        return
    _private(path)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        inode = path.lstat()
        try:
            path.chmod(0o600)
            server.listen(1)
            server.settimeout(0.1)
            yield server
        finally:
            if path.exists() and os.path.samestat(inode, path.lstat()):
                path.unlink()


def _private(path: Path):
    parent = path.parent.stat()
    if (
        not stat.S_ISDIR(parent.st_mode)
        or parent.st_uid != os.getuid()
        or parent.st_mode & 0o077
        or not path.is_absolute()
    ):
        raise Failure("invalid_configuration", stage="rehearsal")


def review(path: Path, body: dict) -> dict:
    """A private local operator call. No Gateway token is accepted here."""
    if not isinstance(body, dict) or body.get("op") not in ("review", "portfolio"):
        raise Failure("forbidden", stage="operator")
    raw = encode(body)
    try:
        _private(path)
        target = path.lstat()
        if not stat.S_ISSOCK(target.st_mode) or target.st_uid != os.getuid() or target.st_mode & 0o077:
            raise Failure("invalid_configuration", stage="operator")
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(12)
            conn.connect(str(path))
            conn.sendall(raw + b"\n")
            with conn.makefile("rb") as incoming:
                line = incoming.readline(LIMIT + 2)
        if not line.endswith(b"\n"):
            raise Failure("outcome_unknown", stage="operator")
    except OSError:
        raise Failure("outcome_unknown", stage="operator") from None
    reply = decode(line[:-1])
    if not isinstance(reply, dict):
        raise Failure("invalid_response", stage="operator")
    if reply.get("ok") is False:
        raise Failure(identifier(reply.get("error")), stage=identifier(reply.get("stage")))
    value = reply.get("value")
    if reply.get("ok") is not True or not isinstance(value, dict) or value.get("trade") is not False:
        raise Failure("invalid_response", stage="operator")
    return value


def idle(owner: Deployment, server: socket.socket | None):
    if server is None:
        time.sleep(0.1)
        return
    try:
        connection, _ = server.accept()
    except TimeoutError:
        return
    with connection:
        connection.settimeout(1)
        try:
            with connection.makefile("rb") as incoming:
                line = incoming.readline(LIMIT + 2)
            if len(line) > LIMIT + 1 or not line.endswith(b"\n"):
                raise Failure("invalid_input", stage="rehearsal")
            result = {"ok": True, "value": _request(owner, decode(line[:-1]))}
        except Failure as error:
            result = error.response()
        except OSError:
            result = Failure("connection_failed", stage="rehearsal").response()
        try:
            try:
                outbound = encode(result)
            except Failure as error:
                outbound = encode(error.response())
            connection.sendall(outbound + b"\n")
        except OSError:
            pass
