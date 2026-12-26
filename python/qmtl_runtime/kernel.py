"""A single request/response stream per owning service."""

from __future__ import annotations

from pathlib import Path
from selectors import DefaultSelector, EVENT_READ
from subprocess import Popen, PIPE, TimeoutExpired
from threading import Lock
from typing import Any, NamedTuple

from .transport import Failure, LIMIT, decode, encode, identifier


class Reply(NamedTuple):
    value: Any
    request_bytes: int
    response_bytes: int


class Kernel:
    def __init__(self, path: Path, *, journal: bool = False):
        command = [str(path), "--journal"] if journal else [str(path)]
        # One response per line. Simultaneous callers cannot exchange replies.
        self._pipe = Lock()
        self._selector = DefaultSelector()
        try:
            self._process = Popen(command, stdin=PIPE, stdout=PIPE)
            self._selector.register(self._process.stdout, EVENT_READ)
        except BaseException:
            if hasattr(self, "_process"):
                self.close()
            else:
                self._selector.close()
            raise

    def __call__(self, op: str, **parameters):
        return self.exchange(op, **parameters).value

    def exchange(self, op: str, **parameters) -> Reply:
        payload = encode({"op": op, **parameters}) + b"\n"
        with self._pipe:
            if self._process.poll() is not None:
                raise Failure("kernel_unavailable", stage="kernel")
            try:
                self._process.stdin.write(payload)
                self._process.stdin.flush()
                if not self._selector.select(5):
                    self.close()
                    raise Failure("kernel_unavailable", stage="kernel")
                line = self._process.stdout.readline(LIMIT + 1)
                if not line.endswith(b"\n"):
                    self.close()
                    raise Failure("kernel_unavailable", stage="kernel")
                result = decode(line)
            except (OSError, ValueError):
                raise Failure("kernel_unavailable", stage="kernel") from None
        if not result["ok"]:
            raise Failure(identifier(result["error"]), stage=op)
        # Requests are bounded before the newline, responses include it.
        return Reply(result["value"], len(payload) - 1, len(line))

    def alive(self) -> bool:
        return self._process.poll() is None

    def close(self):
        self._selector.close()
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except TimeoutExpired:
                self._process.kill()
                self._process.wait()
        self._process.stdin.close()
        self._process.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
