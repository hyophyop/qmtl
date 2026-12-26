"""Lifecycle checks from outside the clean installed runtime."""

from __future__ import annotations

import os
import socket
import subprocess
import time


def _lineage(pid):
    """Capture only descendant PIDs. Do not read command lines or signal external processes."""
    table = subprocess.check_output(["ps", "-axo", "pid=,ppid="], text=True)
    children = {}
    for line in table.splitlines():
        child, parent = map(int, line.split())
        children.setdefault(parent, []).append(child)
    queue = [pid]
    for parent in queue:
        queue.extend(children.get(parent, []))
    return dict(enumerate(queue[1:]))


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def _assert_gone(status, path):
    deadline = time.monotonic() + 30
    while path.exists() or any(map(_alive, status["children"].values())):
        if time.monotonic() > deadline:
            raise AssertionError("owned processes or private endpoint survived cancellation")
        time.sleep(0.05)
    for port in status["ports"].values():
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", port)) != 0


def cancelled(install, sdk, read_json, control, *, during_start: bool):
    label = f"{sdk}-cancel-{int(during_start)}"
    root = install.root / label
    path = install.root / f"{label}.sock"
    proc = subprocess.Popen(
        [install.tools / sdk, "client", "--project", root, "--control", path],
        cwd=install.root,
        env=install.env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        proc.stdin.write(b'{"op":"ready"}\n')
        proc.stdin.flush()
        if during_start:
            deadline = time.monotonic() + 20
            while not (root / "questdb/console.log").exists():
                assert time.monotonic() < deadline and proc.poll() is None
                time.sleep(0.005)
            assert path.exists()
            descendants = _lineage(proc.pid)
            while len(descendants) < 2:
                assert time.monotonic() < deadline and proc.poll() is None
                time.sleep(0.01)
                descendants = _lineage(proc.pid)
            status = {"children": descendants, "ports": {}}
        else:
            assert read_json(proc)["ok"]
            status = control(path, "status")
            assert len(status["children"]) == 5
        proc.terminate()
        proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stdin.close()
        proc.stdout.close()
    _assert_gone(status, path)
    assert (root / "identity.json").is_file()
