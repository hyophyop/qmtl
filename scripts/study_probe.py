"""One real SDK, Gateway, DAG and policy owner per build. No trading client."""

from __future__ import annotations

from contextlib import closing, contextmanager, ExitStack
from http.client import HTTPConnection, HTTPResponse
from importlib.util import find_spec
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns as clock
from unittest.mock import patch

from examples.python.forecast import study
from qmtl import Session
from qmtl.session import Target
from qmtl_runtime import forecast
from qmtl_runtime.deployment import Deployment
from scripts.forecast_cases import check_chain, digest
from scripts.latency_io import kernel_path


def requests():
    for operation in ("lookup", "resume", "trace"):
        for kind in ("fit", "forecast", "grade"):
            yield operation, kind


def validate(chain, answers):
    for (op, kind), answer in zip(requests(), answers, strict=True):
        expected = chain[kind]
        grant = "lookup" if op != "resume" else kind
        if answer["receipt"] != expected["receipt"] or answer["grant"] != {
            **expected["grant"],
            "action": grant,
        }:
            raise ValueError(f"{op}/{kind}: identity changed")
        if answer["progress"] != progress(expected, op):
            raise ValueError(f"{op}/{kind}: result changed")


def progress(receipt, op):
    return {
        key: value for key, value in receipt["progress"].items() if op == "trace" or key != "trace"
    }


def timed(session, chain):
    calls = [(getattr(session, op), "example-" + kind) for op, kind in requests()]
    answers, times = [], []
    load = list(os.getloadavg())
    for call, key in calls:
        start = clock()
        result = call(key)
        finish = clock()
        answers.append(result)
        times.append([start, finish])
    validate(chain, answers)
    return dict(load=load, times=times, answers=digest(answers))


def volume(owner, chain):
    """Meter a fresh or occupied Gateway-DAG link, outside all timed runs."""
    target = owner._channel("dag")
    # Read already confirmed submissions. Never write the live owner's database.
    db = (owner.data / "gateway" / "state.sqlite").as_uri() + "?mode=ro"
    with (
        closing(sqlite3.connect(db, uri=True)) as proofs,
        traffic(target) as (counts, sent),
        ExitStack() as scope,
    ):
        proofs.row_factory = sqlite3.Row
        options = {}
        if find_spec("qmtl_runtime.admission") is not None:
            from qmtl_runtime.admission import reads

            options["confirm"] = scope.enter_context(reads(target))
        for op, kind in requests():
            expected = chain[kind]
            trace = expected["progress"]["trace"]
            submission = {k: v for k, v in trace["binding"].items() if k != "project"}
            submission["dag"] = trace["input"]
            report = forecast.recover_or_run(
                proofs, target, submission, operation="run" if op == "resume" else op, **options
            )
            if op == "trace":
                report["trace"].update(
                    request=trace["request"], current_artifact=trace["current_artifact"]
                )
            if report != progress(expected, op):
                raise ValueError(f"{op}/{kind}: measured reply changed")
    return counts, [[n, row[3]] for n, row in zip(sent, counts, strict=True)]


@contextmanager
def traffic(target):
    """Track each HTTP message and connection on exactly one loopback link."""
    counts, sent = [], []

    class Meter(HTTPResponse):
        def begin(self):
            read = self.fp.readline

            def line(*args):
                part = read(*args)
                counts[-1][2] += len(part)
                return part

            with patch.object(self.fp, "readline", line):
                super().begin()

        def read(self, *args):
            raw = super().read(*args)
            counts[-1][3] += len(raw)
            return raw

    class Link(HTTPConnection):
        response_class = Meter

        def request(self, method, url, body, headers):
            counts.append([0, 0, 0, 0])
            sent.append(len(body))
            super().request(method, url, body, headers)

        def connect(self):
            super().connect()
            counts[-1][0] += 1

        def send(self, data):
            super().send(data)
            counts[-1][1] += len(data)

    def opened(address, timeout, trust):
        assert address == target.address and address.scheme == "http"
        return Link(address.host, address.port, timeout=timeout)

    with patch.object(type(target.address), "connect", opened):
        yield counts, sent


def world_volume(owner):
    """Probe both readers outside all timed blocks."""
    target = owner._channel("world")

    def once(subject, world, action):
        return target.call(dict(op="admit", subject=subject, world=world, action=action))

    with traffic(target) as (counts, _), ExitStack() as scope:
        gateway = dag = once
        if find_spec("qmtl_runtime.admission") is not None:
            from qmtl_runtime.admission import admissions

            gateway = scope.enter_context(admissions(target))
            dag = scope.enter_context(admissions(target))
        for op, kind in requests():
            rule = kind if op == "resume" else "lookup"
            for reader, action in (
                (gateway, "lookup"),
                (gateway, rule),
                (dag, "lookup"),
                (gateway, "lookup"),
            ):
                grant = reader("researcher", "research", action)
                if grant != dict(
                    world="research",
                    action=action,
                    domain="research_data",
                    trade=False,
                    read=True,
                    version=1,
                ):
                    raise ValueError("admission changed")
    return counts


def main():
    if Path(forecast.__file__).resolve().parent != Path.cwd() / "python/qmtl_runtime":
        raise ValueError("wrong study owner")
    with (
        TemporaryDirectory() as folder,
        Deployment(Path(folder), kernel_path(), mode="pseudo-distributed") as owner,
        Session(Target(owner.client(), owner.mode), None) as session,
    ):
        # The service already has two readers once the SDK has run the study.
        # Probe ordinary reuse before it and over-capacity fallback afterwards.
        idle = world_volume(owner)
        chain = study(session)
        check_chain(chain, owner.build)
        for line in sys.stdin:
            if line.strip() == "volume":
                occupied = world_volume(owner)
                busy, bodies = volume(owner, chain)
                # Release the Gateway's warm link. The new DAG must confirm the
                # same results before and after the SDK warms up again.
                owner.stop("dag")
                owner.start("dag")
                confirmations, checked = volume(owner, chain)
                if bodies != checked:
                    raise ValueError("confirmation changed across restart")
                timed(session, chain)
                result = dict(
                    chain=chain,
                    artifact=owner.build,
                    volumes=bodies,
                    confirmations=confirmations,
                    busy=busy,
                    admissions=idle,
                    occupied=occupied,
                )
            elif line.strip() == "time":
                result = timed(session, chain)
            else:
                raise ValueError("unknown request")
            print(json.dumps(result, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
