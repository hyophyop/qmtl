"""Stop the local sender after consumption. Recover with a different connection."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

from qmtl_runtime.dispatch import Journal, command_record, recoverable
from qmtl_runtime.dispatch_gate import Intent, Lane
from qmtl_runtime.dispatch_mock import Recorder, reconcile, ticket
from qmtl_runtime.dispatch_pool import Link, Pool
from qmtl_runtime.transport import decode, encode

from .dispatch_cases import case, config, prepared, record, request, send, trade

DATA = case("network_paths")[0]["send"]
REQUEST = request(DATA["command"], DATA["reservation_units"])
CANCEL = Link("urgent", Lane.CANCEL, 1)


def proposal(key="open"):
    event = send(REQUEST)
    return Intent.request(key, version=event["version"], command=event["command"], cut=event["cut"])


def crash(path, kernel, point):
    links = tuple(Link(name, Lane.NEW, 1, state == "ready") for name, state in DATA["preparation"])
    size = DATA["lost_after_consumption"][point]
    checks = 0

    def interrupt():
        nonlocal checks
        # Selection, recheck inside the journal, then before each short write.
        checks += 1
        if (size == 0 and checks == 3) or (0 < size < DATA["request_bytes"] and checks == 4):
            stop()
        return 122

    def stop():
        peer = client.pairs[slot.attempt.connection].peer
        prefix = bytearray()
        while len(prefix) < size:
            chunk = peer.recv(size - len(prefix))
            if not chunk:
                raise RuntimeError("incomplete peer read")
            prefix.extend(chunk)
        peer.setblocking(False)
        try:
            if peer.recv(1):
                raise RuntimeError("unexpected write")
        except BlockingIOError:
            pass
        sys.stdout.buffer.write(encode(dict(peer=prefix.hex(), attempt=slot.attempt.wire())))
        sys.stdout.buffer.flush()
        os.kill(os.getpid(), signal.SIGKILL)

    with (
        Journal(path, kernel, config(), create=True) as owner,
        Recorder(Pool.open(1, links + (CANCEL,)), interrupt) as client,
    ):
        record(owner, prepared(REQUEST))
        slot = client.prepare(proposal(), DATA["expires_us"]).slot
        result = client.send(owner, slot, chunk=size or DATA["request_bytes"])
        if not result.complete or point != "response_lost":
            raise RuntimeError("unexpected completion")
        stop()


def trial(root: Path, kernel: Path, point: str):
    path = root / f"mock-{point}.db"
    proc = subprocess.run(
        [sys.executable, "-m", "scripts.send_loss", path, kernel, point],
        timeout=20,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != -signal.SIGKILL:
        raise RuntimeError(proc.stderr.decode())
    child = decode(proc.stdout)
    peer = bytes.fromhex(child["peer"])
    link = Link(DATA["on_restart"]["available_path"], Lane.NEW, 2)
    with (
        Journal(path, kernel, config()) as owner,
        Recorder(Pool.open(2, (link, CANCEL)), lambda: 123) as client,
    ):
        prefix = owner.read()
        (issued,) = prefix.issued
        frame = prefix.frames[-1]
        original = ticket(command_record(frame))
        if (
            child["attempt"] != issued.attempt.wire()
            or peer != original[: DATA["lost_after_consumption"][point]]
        ):
            raise RuntimeError("delivery mismatch")
        retry = client.prepare(proposal(), 125).slot
        duplicate = client.send(owner, retry)
        if not duplicate.duplicate or owner.read() != prefix:
            raise RuntimeError("consumption changed")
        another = client.prepare(proposal("other"), 125).slot
        refused = client.send(owner, another)
        if refused.reason != "already_consumed":
            raise RuntimeError("reissued")
        socket = client.pairs[link.name].peer
        socket.setblocking(False)
        try:
            socket.recv(1)
        except BlockingIOError:
            pass
        else:
            raise RuntimeError("unexpected peer bytes or EOF")
        for i, (path_name, command, fill, quantity) in enumerate(DATA["late_fills"]):
            if command != issued.order or path_name not in (issued.attempt.connection, link.name):
                raise RuntimeError("unrelated notification")
            reconcile(owner, issued, f"fill{i}", trade(REQUEST, 124 + i, quantity, fill))
        restored = owner.read()
        if restored.issued != prefix.issued or client.pool.outstanding:
            raise RuntimeError("changed original authority")
    with Journal(path, kernel, config()) as again:
        if again.read() != restored:
            raise RuntimeError("replay diverged")
    return dict(
        point=point,
        peer_bytes=len(peer),
        ticket_bytes=len(original),
        path=issued.attempt.connection,
        attempt=issued.attempt.number,
        command=issued.attempt.command,
        identity=issued.fingerprint,
        after=link.name,
        state=recoverable(frame)["action"],
        held_while_unknown=frame["reserved"],
        consumptions=len(restored.issued),
        reissues=len(restored.issued) - len(prefix.issued),
        remaining_units=restored.frames[-1]["reserved"],
        unique_filled_units=restored.frames[-1]["used"],
    )


if __name__ == "__main__":
    crash(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
