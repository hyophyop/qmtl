"""One complete request and response at a time on a service's private kernel pipe."""

from __future__ import annotations

import os
from pathlib import Path
from selectors import DefaultSelector, EVENT_READ, EVENT_WRITE
from subprocess import Popen, PIPE, TimeoutExpired
from threading import Lock
from time import monotonic_ns
from typing import Any, BinaryIO, NamedTuple

from .transport import Failure, LIMIT, decode, encode, identifier

BUDGET_NS = 5_000_000_000


class Reply(NamedTuple):
    value: Any
    request_bytes: int
    response_bytes: int


class Refusal(NamedTuple):
    code: str
    context: dict[str, str] | None = None


def remaining_ns(deadline: int, now: int) -> int | None:
    return deadline - now if now < deadline else None


def _timeout(deadline: int) -> float:
    budget = remaining_ns(deadline, monotonic_ns())
    if budget is None:
        raise TimeoutError
    return budget / 1_000_000_000


def _answer(line: bytes, request_bytes: int) -> Reply | Refusal:
    result = decode(line)
    match result:
        case {"ok": True, "value": value} if len(result) == 2:
            return Reply(value, request_bytes, len(line))
        case {"ok": False, "error": error} if len(result) == 2:
            return Refusal(identifier(error))
        case {"ok": False, "error": "noncausal_input", "bidRise@1": str(path)} if len(result) == 3:
            names = {"i": ".input", "l": ".left", "r": ".right"}
            if len(path) > 7 or any(step not in names for step in path):
                raise ValueError("invalid feature path")
            port = "feature" + "".join(names[step] for step in path)
            return Refusal("noncausal_input", {"source": "bidRise@1", "port": port})
        case _:
            raise ValueError("invalid kernel reply")


def _send(pipe: BinaryIO, payload: bytes, deadline: int) -> None:
    # Small requests normally complete in one nonblocking write. Only register
    # a writable descriptor when a larger request fills the pipe.
    sent = pipe.write(payload) or 0
    if sent == len(payload):
        return
    with DefaultSelector() as writable:
        writable.register(pipe, EVENT_WRITE)
        data = memoryview(payload)
        while sent < len(data):
            if not writable.select(_timeout(deadline)):
                raise TimeoutError
            _timeout(deadline)
            sent += pipe.write(data[sent:]) or 0


def _receive(pipe: BinaryIO, readable: DefaultSelector, deadline: int) -> bytes:
    line = bytearray()
    while len(line) <= LIMIT:
        if not readable.select(_timeout(deadline)):
            raise TimeoutError
        chunk = pipe.read(min(65536, LIMIT + 1 - len(line)))
        if chunk is None:
            continue
        if not chunk:
            raise BrokenPipeError
        end = chunk.find(b"\n")
        if end >= 0:
            _timeout(deadline)
            if end != len(chunk) - 1:
                raise ValueError("unexpected bytes after kernel reply")
            if not line:
                return chunk
            line.extend(chunk)
            return bytes(line)
        line.extend(chunk)
    raise ValueError("missing kernel reply delimiter")


class Kernel:
    def __init__(self, path: Path, *, journal: bool = False):
        command = [str(path), "--journal"] if journal else [str(path)]
        # No request IDs on this pipe. Hold one turn through validation or retirement.
        self._pipe = Lock()
        self._selector = DefaultSelector()
        try:
            self._process = Popen(command, stdin=PIPE, stdout=PIPE, bufsize=0)
            # Raw nonblocking pipes return None when the OS would block.
            os.set_blocking(self._process.stdin.fileno(), False)
            os.set_blocking(self._process.stdout.fileno(), False)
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
            if not self.alive():
                raise Failure("kernel_unavailable", stage="kernel")
            try:
                deadline = monotonic_ns() + BUDGET_NS
                _send(self._process.stdin, payload, deadline)
                line = _receive(self._process.stdout, self._selector, deadline)
                # Requests are bounded before the newline, responses include it.
                result = _answer(line, len(payload) - 1)
            except BaseException as exc:
                # The child can still answer after a failed read. A different
                # caller must never consume that result, even after cancellation.
                self._shutdown()
                if isinstance(exc, Failure) and exc.code == "message_limit":
                    raise
                if isinstance(exc, (OSError, ValueError, Failure)):
                    raise Failure("kernel_unavailable", stage="kernel") from None
                raise
        if isinstance(result, Refusal):
            raise Failure(result.code, stage=op, context=result.context)
        return result

    def alive(self) -> bool:
        return not self._process.stdin.closed and self._process.poll() is None

    def close(self):
        with self._pipe:
            self._shutdown()

    def _shutdown(self):
        self._selector.close()
        self._process.stdin.close()
        self._process.stdout.close()
        if self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except TimeoutExpired:
                self._process.kill()
                self._process.wait()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
