"""Paired reads of the same completed, locally generated observations."""

import argparse
import json
import math
import os
import platform
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from time import perf_counter_ns

from qmtl import Recording, Session, read_strategy
from qmtl.session import Target
from qmtl_runtime.admission import admissions
from qmtl_runtime.config import Settings
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.gateway import Gateway
from qmtl_runtime.trace_comparison import Observation, compare
from qmtl_runtime.transport import encode

from . import state_edit_cases
from .composition_probe import age_sample
from .latency_io import kernel_path
from .study_probe import traffic
from .trace_comparison_cases import summary, verify


def prepare(world, case):
    if case == "edits":
        tape = state_edit_cases.tape()
        variants = [state_edit_cases.declaration(name) for name in ("original", "edited")]
    else:
        program, tape, check = age_sample(512)
        variants = [program, program]

    a, b = [
        world.submit(read_strategy(encode(raw)), data=Recording(tape), request_id=f"{case}{i}")
        for i, raw in enumerate(variants)
    ]
    if case == "edits":
        verify(a.compare(b), "both")
    else:
        for run in (a, b):
            check(run.trace()["rows"])
        assert summary(a.compare(b)) == ["complete", 96, None, None, None, None]

    def full():
        return compare(
            Observation.read(a.receipt, a.trace()), Observation.read(b.receipt, b.trace())
        )

    def bounded():
        result = a.compare(b)
        return {k: result[k] for k in ("left", "right", "status", "aligned", "first", "timeline")}

    return {"traces": full, "compare": bounded}


def describe(samples):
    ordered = sorted(samples)
    return dict(
        total_ns=sum(samples),
        **{
            key: ordered[math.ceil(len(samples) * q / 100) - 1]
            for key, q in [("p50_ns", 50), ("p95_ns", 95), ("p99_ns", 99), ("max_ns", 100)]
        },
    )


def volume(counts, sent):
    links, up, header, down = map(sum, zip(*counts, strict=True))
    return dict(
        connections=links, request_body=sum(sent), response_body=down, http_total=up + header + down
    )


def internal(owner, expected):
    """Measure a separate read through the Gateway's actual code and read-only journal."""
    settings = replace(Settings.parse(owner.configuration("gateway")), artifact=owner.build)
    db = (settings.root / "state.sqlite").as_uri() + "?mode=ro"
    body = dict(
        op="compare", world="paper", left=expected["left"]["run"], right=expected["right"]["run"]
    )
    with (
        closing(sqlite3.connect(db, uri=True)) as proofs,
        admissions(settings.channel("world")) as admit,
    ):
        proofs.row_factory = sqlite3.Row
        gateway = Gateway(settings, proofs, None, admit)
        with traffic(gateway.dag) as (counts, sent):
            result = gateway.handle("researcher", body, False)
            assert all(result[key] == value for key, value in expected.items())
        return volume(counts, sent)


def measure(owner, calls, pairs, log):
    expected = calls["traces"]()
    results = dict(gateway_to_dag=internal(owner, expected))
    times = {key: [] for key in calls}
    for label, call in calls.items():
        with traffic(owner.client()) as (counts, sent):
            assert call() == expected
        results[label] = volume(counts, sent)
        for _ in range(3):
            assert call() == expected

    for i in range(pairs):
        for label in reversed(calls) if i % 2 else calls:
            start = perf_counter_ns()
            observed = calls[label]()
            assert observed == expected
            log.write(encode([i, label, summary(observed)]) + b"\n")
            log.flush()
            times[label].append(perf_counter_ns() - start)
    for label, samples in times.items():
        results[label].update(describe(samples))
    return dict(evidence=summary(expected), **results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=256)
    args = parser.parse_args()
    if not __debug__ or args.pairs < 2 or args.pairs % 2:
        parser.error("Enable assertions and use a positive even number of pairs.")
    with (
        tempfile.TemporaryDirectory() as folder,
        Deployment(Path(folder), kernel_path(), mode="pseudo-distributed") as owner,
        Session(Target(owner.client(), owner.mode), None, Path(folder).resolve()) as session,
        tempfile.TemporaryFile() as log,
    ):
        for case in ("edits", "window"):
            calls = prepare(session.world("paper"), case)
            result = measure(owner, calls, args.pairs, log)
            print(
                json.dumps(
                    dict(
                        case=case,
                        pairs=args.pairs,
                        cpu=platform.machine(),
                        system=platform.system(),
                        python=platform.python_version(),
                        load=os.getloadavg(),
                        **result,
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
