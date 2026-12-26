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
from .transport import Failure, decode, encode, fields, identifier


def _request(owner: Deployment, body: dict) -> dict:
    if isinstance(body, dict) and body.get("op") == "review":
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
        fields(body, {"op", "request_id"})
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
    parent = path.parent.stat()
    if (
        not stat.S_ISDIR(parent.st_mode)
        or parent.st_uid != os.getuid()
        or parent.st_mode & 0o077
        or not path.is_absolute()
    ):
        raise Failure("invalid_configuration", stage="rehearsal")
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
                line = incoming.readline(4097)
            if len(line) > 4096 or not line.endswith(b"\n"):
                raise Failure("invalid_input", stage="rehearsal")
            result = {"ok": True, "value": _request(owner, decode(line))}
        except Failure as error:
            result = error.response()
        except OSError:
            result = Failure("connection_failed", stage="rehearsal").response()
        try:
            connection.sendall(encode(result) + b"\n")
        except OSError:
            pass
