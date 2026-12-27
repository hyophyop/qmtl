"""Optional black-box cost probes for the recording trial, never the live service."""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from time import monotonic_ns, thread_time_ns
from unittest.mock import patch

from qmtl_runtime import market_receiver, market_store
from qmtl_runtime.dispatch import Journal
from qmtl_runtime.kernel import Kernel

from .market_recording import Commands


@contextmanager
def detail():
    """Measure only work attributed to a consumer transaction or one issued control.

    The context follows the thread of the synchronous call. Independent lanes
    may overlap. No global timing stack, shared log lock or worker is needed.
    """
    rows = []
    current = ContextVar("transaction", default=None)
    connect = sqlite3.connect
    record = market_store.record
    issue = Commands._issue
    to_thread = asyncio.to_thread
    submitted = ContextVar("submitted", default=None)

    async def schedule(fn, *args, **kwargs):
        if getattr(fn, "__func__", None) is not market_receiver.Lane._commit:
            return await to_thread(fn, *args, **kwargs)
        token = submitted.set(monotonic_ns())
        try:
            return await to_thread(fn, *args, **kwargs)
        finally:
            submitted.reset(token)

    @contextmanager
    def transaction(key):
        log = []
        token = current.set(log)
        start, cpu = monotonic_ns(), thread_time_ns()
        try:
            yield
            used, end = thread_time_ns() - cpu, monotonic_ns()
            rows.append(
                [
                    key,
                    submitted.get() if key[0] in ("select", "hold") else None,
                    start,
                    end,
                    used,
                    log,
                ]
            )
        finally:
            current.reset(token)

    def timed(name, fn):
        @wraps(fn)
        def measure(*args, **kwargs):
            log = current.get()
            if log is None:
                return fn(*args, **kwargs)
            start, cpu = monotonic_ns(), thread_time_ns()
            value = fn(*args, **kwargs)
            used, end = thread_time_ns() - cpu, monotonic_ns()
            sizes = [value.request_bytes + 1, value.response_bytes] if name == "kernel" else []
            log.append([name, start, end, used, *sizes])
            return value

        return measure

    class Observed(sqlite3.Connection):
        __exit__ = timed("commit", sqlite3.Connection.__exit__)

    def opened(*args, **kwargs):
        return connect(*args, factory=Observed, **kwargs)

    @contextmanager
    def access(db):
        log = current.get()
        start, cpu = monotonic_ns(), thread_time_ns()
        with db as connection:
            log.append(["owner", start, monotonic_ns(), thread_time_ns() - cpu])
            yield connection

    def recording(stage):
        def measured(db, job, name, cut, events):
            if not events:
                return record(db, job, name, cut, events)
            kind = "hold" if isinstance(events[0], market_receiver.Interruption) else stage
            with transaction([kind, job.run, name, cut.entries + 1, len(events)]):
                return record(access(db), job, name, cut, events)

        return measured

    def control(commands, index):
        with transaction(["control", index]):
            return issue(commands, index)

    with (
        patch.object(asyncio, "to_thread", schedule),
        patch.object(sqlite3, "connect", opened),
        patch.object(market_receiver, "record", recording("select")),
        patch.object(market_store, "record", recording("apply")),
        patch.object(Commands, "_issue", control),
        patch.object(Kernel, "exchange", timed("kernel", Kernel.exchange)),
        patch.object(Journal, "_snapshot", timed("snapshot", Journal._snapshot)),
    ):
        yield rows
