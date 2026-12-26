"""One real SDK, Gateway, DAG and policy owner per build. No trading client."""

from __future__ import annotations

from contextlib import closing
from http.client import HTTPConnection, HTTPResponse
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
    return {key: value for key, value in receipt["progress"].items() if op == "trace" or key != "trace"}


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
    """Meter only JSON bodies on the Gateway-DAG link, outside all timed runs."""
    target = owner._channel("dag")
    sent, received = [], []
    send, read = HTTPConnection.request, HTTPResponse.read

    def outbound(connection, method, url, body, headers):
        sent.append(len(body))
        return send(connection, method, url, body, headers)

    def inbound(response, limit):
        data = read(response, limit)
        received.append(len(data))
        return data

    # Read already confirmed submissions. Never write the live owner's database.
    db = (owner.data / "gateway" / "state.sqlite").as_uri() + "?mode=ro"
    with (
        closing(sqlite3.connect(db, uri=True)) as proofs,
        patch.object(HTTPConnection, "request", outbound),
        patch.object(HTTPResponse, "read", inbound),
    ):
        for op, kind in requests():
            expected = chain[kind]
            trace = expected["progress"]["trace"]
            submission = {k: v for k, v in trace["binding"].items() if k != "project"}
            submission["dag"] = trace["input"]
            report = forecast.recover_or_run(
                proofs, target, submission, operation="run" if op == "resume" else op
            )
            if op == "trace":
                report["trace"].update(
                    request=trace["request"], current_artifact=trace["current_artifact"]
                )
            if report != progress(expected, op):
                raise ValueError(f"{op}/{kind}: measured reply changed")
    return [list(pair) for pair in zip(sent, received, strict=True)]


def main():
    if Path(forecast.__file__).resolve().parent != Path.cwd() / "python/qmtl_runtime":
        raise ValueError("wrong study owner")
    with (
        TemporaryDirectory() as folder,
        Deployment(Path(folder), kernel_path(), mode="pseudo-distributed") as owner,
        Session(Target(owner.client(), owner.mode), None) as session,
    ):
        chain = study(session)
        check_chain(chain, owner.build)
        for line in sys.stdin:
            if line.strip() == "volume":
                result = dict(chain=chain, artifact=owner.build, volumes=volume(owner, chain))
            elif line.strip() == "time":
                result = timed(session, chain)
            else:
                raise ValueError("unknown request")
            print(json.dumps(result, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
