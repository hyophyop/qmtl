"""Drive the native measurement boundary. Only local files and socketpairs are used."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from time import monotonic_ns

from .strategy_cases import DEFINITIONS, registered


def wire(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def records(data: bytes):
    if data and not data.endswith(b"\n"):
        raise ValueError("incomplete row")
    return tuple(map(json.loads, data.splitlines()))


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def declarations(installed: Path | None = None, *, package: bool = False):
    expected = {**DEFINITIONS, "registered": registered()}
    result = {"fixture": (expected, {})}
    python = installed / "strategies.py" if installed else Path("examples/python/strategies.py")
    rust = (
        installed / "qmtl-strategies"
        if installed
        else Path("rust/qmtl-sdk/target/debug/examples/strategies")
    )
    interpreter = [sys.executable]
    if package:
        tools = installed / "env" / "bin"
        interpreter = [tools / "python", "-I"]
        rust = tools / "qmtl-strategies"
    for name, cmd in [
        ("python", [*interpreter, python, "declare"]),
        ("rust", [rust, "declare"]),
    ]:
        begin = monotonic_ns()
        raw = subprocess.check_output(cmd, timeout=60)
        elapsed = monotonic_ns() - begin
        decoded = json.loads(raw)
        if decoded != expected:
            raise ValueError(f"{name} SDK declaration drift")
        result[name] = (
            decoded,
            {
                "process_ns": elapsed,
                "serialized_bytes": len(raw),
                "digest": digest(raw),
                "program": digest((python if name == "python" else rust).read_bytes()),
            },
        )
    return result


def drain(reader: socket.socket) -> bytes:
    return b"".join(iter(lambda: reader.recv(65536), b""))


@dataclass(frozen=True)
class Raw:
    header: dict
    samples: tuple
    footer: dict
    proof: tuple
    commands: tuple
    costs: dict


def invoke(kernel: Path, spec: dict, *, local_socket=False, cpus=2) -> Raw:
    """Perform one isolated run. Process startup and the peer never enter a stage clock."""
    encoded = wire(spec)
    timeout = 60 + max(spec["schedule_ns"]) / 1e9
    with tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as out:

        def execute(fd):
            command = [kernel, "--probe", str(log.fileno()), str(fd), "+RTS", "-T", f"-N{cpus}", "-RTS"]
            begin = monotonic_ns()
            run = subprocess.run(
                command,
                input=encoded,
                capture_output=True,
                pass_fds=(log.fileno(), fd),
                timeout=timeout,
            )
            elapsed = monotonic_ns() - begin
            if run.returncode:
                raise ValueError(f"probe {run.returncode}: {run.stderr.decode()[:1024]}")
            return elapsed, run.stdout

        if local_socket:
            sending, reading = socket.socketpair()
            with reading, sending, ThreadPoolExecutor(max_workers=1) as executor:
                reading.settimeout(timeout)
                result = executor.submit(drain, reading)
                try:
                    elapsed, metrics = execute(sending.fileno())
                finally:
                    sending.shutdown(socket.SHUT_WR)
                commands = result.result()
        else:
            elapsed, metrics = execute(out.fileno())
            out.seek(0)
            commands = out.read()
        log.seek(0)
        proof = log.read()
    rows = records(metrics)
    if len(rows) != len(spec["events"]) + 2:
        raise ValueError("missing input timing records")
    cost = {
        "process_ns": elapsed,
        "input_digest": digest(encoded),
        "proof_digest": digest(proof),
        "command_digest": digest(commands),
        "metrics_digest": digest(metrics),
        "command_bytes": len(commands),
        "log_bytes": len(proof),
        "metrics_bytes": len(metrics),
        "sdk_event_calls": 0,
        "socket": local_socket,
    }
    return Raw(rows[0], rows[1:-1], rows[-1], records(proof), records(commands), cost)


def kernel_path() -> Path:
    if "QMTL_KERNEL" in os.environ:
        return Path(os.environ["QMTL_KERNEL"]).resolve(strict=True)
    return Path(subprocess.check_output(["cabal", "list-bin", "exe:qmtl-kernel"], text=True).strip())
