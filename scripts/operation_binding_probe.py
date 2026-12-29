"""Pair declaration, registration data and calculation with a flushed local log."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns
from types import FunctionType

import qmtl
from qmtl_runtime.transport import encode

from .event_output_probe import pairs
from .operation_binding_cases import by_builtin, by_name, calculate, required
from .sdk_conformance import FIXTURES, emit
from .wait_deadline_probe import baseline


def payload(recipes):
    return [
        encode(dict(op="register_operation", world="paper", package=r.package())) for r in recipes
    ]


def declarations(sdk, programs):
    # Bind the very same source to each client's types, leaving the runtime fixed.
    sources = [FunctionType(f.__code__, vars(sdk)) for f in (by_name, required, by_builtin)]

    def declare():
        return [
            sdk.operation(name, version=version)(fn)
            for (name, version, _, _), fn in zip(programs, sources, strict=True)
        ]

    return declare


def paths(sdk, data, want):
    declare = declarations(sdk, data["programs"])
    sealed = declare()
    bindings = [r.spec.binding() for r in sealed]
    assert [b["build"] for b in bindings] == want["builds"]
    assert [b["semantic"] for b in bindings] == data["programs"]
    assert encode(calculate(sdk, sealed, data)) == encode(want["results"])

    def complete():
        recipes = declare()
        return [*payload(recipes), encode(calculate(sdk, recipes, data))]

    return {
        "declare": lambda: [encode([r.spec.wire() for r in declare()])],
        "calculate": lambda: [encode(calculate(sdk, sealed, data))],
        "complete": complete,
    }


def timed(call, expected, log):
    def run():
        start = perf_counter_ns()
        batch = call()
        assert batch == expected
        log.writelines(batch)
        log.flush()
        return perf_counter_ns() - start

    return run


def source(sdk):
    module = Path(sdk.__file__).with_name("operations.py")
    return hashlib.sha256(module.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=512)
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("expected a positive pair count")
    baseline(args.before)
    sdks = [sys.modules["prior_sdk"], qmtl]
    case = json.loads((FIXTURES / "operation_bindings.json").read_bytes())
    runs = [paths(sdk, case["input"], case["expected"]) for sdk in sdks]
    for part, call in runs[0].items():
        expected = call()
        assert runs[1][part]() == expected
        with tempfile.TemporaryFile() as log:
            variants = [timed(r[part], expected, log) for r in runs]
            for reverse in (False, True):
                a, b = pairs(args.pairs, reverse, variants)
                emit(
                    part=part,
                    pairs=args.pairs,
                    reverse=reverse,
                    operations_sha256=[source(s) for s in sdks],
                    system=platform.platform(),
                    python=platform.python_version(),
                    load=os.getloadavg(),
                    log_bytes=sum(map(len, expected)),
                    registration_bytes=[len(x) for x in expected[:-1]],
                    http_bytes=0,
                    before=a,
                    after=b,
                )


if __name__ == "__main__":
    main()
