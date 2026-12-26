"""Disjoint wall spans with caller CPU deltas, for isolated timing workers only."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from functools import wraps
from http.client import HTTPConnection, HTTPResponse
from time import perf_counter_ns as clock
from time import thread_time_ns as cpu
from unittest.mock import patch

from qmtl_runtime.dispatch import Journal
from qmtl_runtime.kernel import Kernel


def timed(log, name, operation, sizes=None):
    @wraps(operation)
    def measured(*args, **kwargs):
        start = clock()
        before = cpu()
        result = operation(*args, **kwargs)
        used = cpu() - before
        end = clock()
        extra = sizes(result, kwargs) if sizes else ()
        log.append([name, start, end, used, *extra])
        return result

    return measured


@contextmanager
def recording():
    """Connection exit includes any wait for the configured commit protocol."""
    log = []
    connect = sqlite3.connect

    class Observed(sqlite3.Connection):
        __exit__ = timed(log, "commit", sqlite3.Connection.__exit__)

    def opened(*args, **kwargs):
        return connect(*args, factory=Observed, **kwargs)

    def size(reply, _):
        return reply.request_bytes + 1, reply.response_bytes

    with (
        patch.object(sqlite3, "connect", opened),
        patch.object(Kernel, "exchange", timed(log, "kernel", Kernel.exchange, size)),
        patch.object(Journal, "_snapshot", timed(log, "snapshot", Journal._snapshot)),
    ):
        yield log


@contextmanager
def client():
    log = []

    def sent(_, options):
        return (len(options["body"]),)

    def received(data, _):
        return (len(data),)

    with (
        patch.object(
            HTTPConnection, "request", timed(log, "request", HTTPConnection.request, sent)
        ),
        patch.object(
            HTTPConnection, "getresponse", timed(log, "headers", HTTPConnection.getresponse)
        ),
        patch.object(HTTPResponse, "read", timed(log, "read", HTTPResponse.read, received)),
    ):
        yield log
