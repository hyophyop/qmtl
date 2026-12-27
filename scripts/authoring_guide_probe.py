"""Pair exports of the same fifteen checked guide declarations with a local result log."""

import argparse
import json
import os
import platform
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns

import qmtl

from examples.python.authoring_guide import declarations

from .authoring_guide_checks import check_declarations
from .event_output_probe import pairs
from .wait_deadline_probe import baseline


def exporter(sdk, expected, log):
    programs = [sdk.read_strategy(blob) for blob in expected]

    def measure():
        start = perf_counter_ns()
        batch = [p.export() for p in programs]
        assert batch == expected
        log.writelines(batch)
        log.flush()
        return perf_counter_ns() - start

    return measure


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=1024)
    args = parser.parse_args()
    baseline(args.before)
    prior = sys.modules["prior_sdk"]
    plans, _ = declarations()
    output = {key: program.export() for key, program in plans.items()}
    check_declarations({key: json.loads(blob) for key, blob in output.items()})
    batch = list(output.values())
    with tempfile.TemporaryFile() as log:
        variants = [exporter(sdk, batch, log) for sdk in (prior, qmtl)]
        for reverse in (False, True):
            measurements = pairs(args.pairs, reverse, variants)
            print(
                json.dumps(
                    dict(
                        plans=len(batch),
                        pairs=args.pairs,
                        reverse=reverse,
                        export_bytes=sum(map(len, batch)),
                        http_bytes=0,
                        python=platform.python_version(),
                        cpu=platform.machine(),
                        load=os.getloadavg(),
                        before=measurements[0],
                        after=measurements[1],
                    )
                )
            )


if __name__ == "__main__":
    main()
