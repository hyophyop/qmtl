"""Isolated cost probe. The public receiver has no access to an order authority."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import monotonic_ns, thread_time_ns

from qmtl_runtime.dispatch import Journal
from qmtl_runtime.dispatch_path import Attempt
from qmtl_runtime.kernel import Kernel

from .action_cases import episode
from .action_trial import boundary, prepare
from .dispatch_trial import same
from .latency_io import digest, kernel_path


def micros():
    return monotonic_ns() // 1000


class Commands:
    """A fresh, pre-admitted M9 recording account per scheduled control.

    Only the end-to-end cost probe links the two timelines. The simulated X
    instrument, quantities, clocks and grants never come from the exchange.
    """

    def __init__(self, root: Path, n: int):
        self.root = root
        self.indices = range(0, n, 20)
        self.records = []
        self.handles = {}
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.stack = ExitStack()
        self.trial = episode("after_final")
        self.futures = []
        self.attempts = {}

    def prepare(self):
        path = kernel_path()
        with Kernel(path) as kernel:
            self.frames, payloads = prepare(kernel, self.trial)
        self.expected = payloads["open"]
        if [k for k, _ in self.trial.events[4:7]] != ["X", "reserve", "open"]:
            raise ValueError("recording control changed")
        for i in self.indices:
            account = self.stack.enter_context(
                Journal(self.root / f"account-{i}", path, self.trial.config, create=True)
            )
            write, read = self.stack.enter_context(
                boundary(self.root / f"destination-{i}", "record")
            )
            initial = [account.apply(*event).frame for event in self.trial.events[:4]]
            same(self.frames[:4], initial)
            self.handles[i] = (account, write, read)
            command = self.frames[6]["command"]["id"]
            self.attempts[i] = Attempt(command, 1, "file", f"destination-{i}", 1, 1, 1)

    def send(self, index):
        if index in self.indices:
            self.futures.append(self.pool.submit(self._issue, index))

    def _issue(self, index):
        start = micros()
        cpu = thread_time_ns()
        account, write, _ = self.handles[index]
        changes = account.apply_ready(self.trial.events[4:7], attempt=self.attempts[index])
        recorded = micros()
        payload = changes[-1].outbound
        if payload is None:
            raise ValueError("recording command never issued")
        write(payload)
        end = micros()
        self.records.append([index, start, recorded, end, len(payload), thread_time_ns() - cpu])
        same(self.frames[4:7], [x.frame for x in changes])
        if any(c.duplicate for c in changes) or payload != self.expected:
            raise ValueError("repeated or changed effects")

    def finish(self):
        for future in self.futures:
            future.result()
        return dict(rows=self.records, payload=digest(self.expected))

    def verify(self):
        emitted = {r[0] for r in self.records}
        for i, (account, _, read) in self.handles.items():
            recovered = account.read()
            same(self.frames[: 7 if i in emitted else 4], recovered.frames)
            expected = [self.attempts[i]] if i in emitted else []
            if [r.attempt for r in recovered.issued] != expected:
                raise ValueError("unmatched recording destination")
            if read() != (self.expected if i in emitted else b""):
                raise ValueError("different bytes at file boundary")

    def close(self):
        self.stack.close()


@contextmanager
def recording(root: Path, n: int, *, rank: int = 0, count: int = 1):
    commands = Commands(root, n)
    if count > 1:
        commands.indices = commands.indices[rank::count]
    with commands.pool:
        try:
            commands.pool.submit(commands.prepare).result()
            yield commands
            commands.pool.submit(commands.verify).result()
        finally:
            commands.pool.submit(commands.close).result()
