"""A single request/response stream per owning service."""

from __future__ import annotations

from pathlib import Path
from selectors import DefaultSelector, EVENT_READ
from subprocess import Popen, PIPE, TimeoutExpired
from threading import Lock

from .transport import Failure, LIMIT, decode, encode, identifier


class Kernel:
    def __init__(self, path: Path):
        self._process = Popen([str(path)], stdin=PIPE, stdout=PIPE)
        # A pipe has one response per line, with no out-of-order request IDs.
        self._pipe = Lock()

    def __call__(self, op: str, **parameters):
        payload = encode({"op": op, **parameters}) + b"\n"
        with self._pipe:
            if self._process.poll() is not None:
                raise Failure("kernel_unavailable", stage="kernel")
            try:
                self._process.stdin.write(payload)
                self._process.stdin.flush()
                with DefaultSelector() as selector:
                    selector.register(self._process.stdout, EVENT_READ)
                    if not selector.select(5):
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
        return result["value"]

    def alive(self) -> bool:
        return self._process.poll() is None

    def close(self):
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
