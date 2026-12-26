"""Isolated sender. Runs from stdin configuration with a disposable local filesystem."""

import json
import os
from pathlib import Path
import platform
import socket
import ssl
import sys


def run(profile):
    host = "host.docker.internal"
    local = Path("/tmp/sender-journal")
    if local.exists():
        raise RuntimeError("stale sender storage")
    trust = ssl.create_default_context(cadata=profile["ca"])
    with socket.create_connection((host, profile["port"]), timeout=20) as connection:
        with trust.wrap_socket(connection, server_hostname=host) as link:
            with link.makefile("rb") as source:

                def submit(**fields):
                    link.sendall(json.dumps(fields).encode() + b"\n")

                submit(
                    role=profile["role"],
                    identity=profile["identity"],
                    empty=not local.exists(),
                    system=[platform.system(), platform.release(), platform.machine()],
                )
                receipt = json.loads(source.readline(8192))
                if profile["role"] == "recover":
                    if receipt["action"] != "reconcile" or receipt["resends"] != 0:
                        raise RuntimeError("unreconciled restart")
                    submit(restored=receipt["digest"])
                    return
                with local.open("xb") as output:
                    output.write(json.dumps(receipt).encode())
                    output.flush()
                    os.fsync(output.fileno())
                # The other end is an isolated recording sink. It consumes a
                # complete frame and terminates this sender without replying.
                submit(record=json.loads(local.read_text()))
                if source.readline(1):
                    raise RuntimeError("unexpected reply")
                raise RuntimeError("expected interruption")


if __name__ == "__main__":
    run(json.loads(sys.stdin.readline()))
