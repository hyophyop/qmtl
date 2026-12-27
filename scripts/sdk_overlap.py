"""Matched SDK queries during quiet periods and independent recording workloads."""

from __future__ import annotations

import multiprocessing
import os
from contextlib import contextmanager
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns as clock
from time import sleep
from time import thread_time_ns as cpu

from qmtl import Session
from qmtl.session import Target
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.dispatch import Authority, Journal

from examples.python.forecast import study
from scripts.dispatch_cases import config, quote
from scripts.forecast_cases import check_chain, digest
from scripts.ready_meter import client, recording
from scripts.study_probe import requests, timed, validate

ORDER = list(permutations(("idle", "full", "process_wal"))) * 4
QUOTES = 24
PERIOD = 10_000_000
LOOPS = 4


def wait(until):
    remaining = until - clock()
    while remaining > 0:
        sleep(remaining / 1e9)
        remaining = until - clock()


def read(channel):
    if not channel.poll(30):
        raise TimeoutError("paired measurement stopped responding")
    return channel.recv()


def writer(channel, kernel):
    while (mode := read(channel)) is not None:
        writes = []
        authority = Authority.SENDER if mode == "idle" else Authority(mode)
        with (
            TemporaryDirectory() as tmp,
            recording() as log,
            Journal(
                Path(tmp) / "wal", kernel, config(), create=True, location=authority
            ) as journal,
        ):
            channel.send(
                [
                    journal._db.execute("pragma " + k).fetchone()[0]
                    for k in ("journal_mode", "synchronous", "fullfsync")
                ]
            )
            start = read(channel)
            for i in range(QUOTES):
                wait(start + i * PERIOD)
                if mode == "idle":
                    continue
                log.clear()
                effect = journal.apply(f"q{i}", quote(i + 1, i + 1))
                if (
                    effect.outbound
                    or effect.duplicate
                    or "reason" in effect.frame
                    or log[-1][0] != "commit"
                ):
                    raise ValueError("unexpected recording")
                writes.append(log[-1][1:])
            if len(journal.read().events) != len(writes):
                raise ValueError("missing quote")
        channel.send(writes)


@contextmanager
def paired(kernel):
    ctx = multiprocessing.get_context("spawn")
    reader, child = ctx.Pipe()
    process = ctx.Process(target=writer, args=(child, kernel))
    process.start()
    child.close()
    try:
        yield reader
        reader.send(None)
    finally:
        reader.close()
        process.join(10)
        if process.is_alive():
            process.terminate()
            process.join(5)
    if process.exitcode != 0:
        raise RuntimeError("recording control failed")


def sample(session, chain, channel, mode):
    calls = [(getattr(session, op), "example-" + kind) for op, kind in requests()]
    answers, spans = [], []
    channel.send(mode)
    flags = read(channel)
    with client() as log:
        load = os.getloadavg()
        start = clock() + 5_000_000
        channel.send(start)
        wait(start)
        for _ in range(LOOPS):
            group = []
            for call, key in calls:
                log.clear()
                begin = clock()
                before = cpu()
                answer = call(key)
                used = cpu() - before
                end = clock()
                spans.append([begin, end, used, log.copy()])
                group.append(answer)
            answers.append(group)
    writes = read(channel)
    for group in answers:
        validate(chain, group)
    return dict(
        mode=mode,
        flags=flags,
        start=start,
        spans=spans,
        writes=writes,
        load=load,
        answers=[digest(group) for group in answers],
    )


def capture(kernel, order=ORDER):
    with (
        TemporaryDirectory() as tmp,
        Deployment(Path(tmp), kernel, mode="pseudo-distributed") as owner,
        Session(Target(owner.client(), owner.mode), None) as session,
        paired(kernel) as channel,
    ):
        chain = study(session)
        check_chain(chain, owner.build)
        timed(session, chain)
        return dict(
            artifact=owner.build,
            chain=chain,
            samples=[sample(session, chain, channel, mode) for group in order for mode in group],
        )
