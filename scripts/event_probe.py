"""Compare the two materialized execution forms under identical local replay.

The checker accepts the authored strategy before timing. The SDK reference
retains the initial form. The execution owner must recheck the same graph and
compute the same rows for either representation.
"""

import argparse
import json
import os
import platform
import tempfile
from pathlib import Path
from time import perf_counter_ns

from qmtl import Recording, read_strategy, simulate
from qmtl.authoring import draft
from qmtl_runtime.authoring import prepare
from qmtl_runtime.catalog import EXAMPLES
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.permissions import INITIAL
from qmtl_runtime.recording import parse
from qmtl_runtime.transport import decode, encode

from examples.python.event_rules import edit

from .event_cases import FORMS, original, tape, verify
from .world_planning import Context, Meter, summarize


def packets(kernel, name, edited):
    program = read_strategy(encode(FORMS[name] if name in FORMS else original(name)))
    value = edit(program) if edited else program
    recording = Recording(tape(name))
    request = draft(value, data=recording, action=simulate)
    before = encode(request)
    prepared = prepare(Context(), "ann", INITIAL, kernel, EXAMPLES, request, None)
    assert encode(request) == before
    row = decode(prepared.dag)
    variants = [dict(row, strategy=value.wire()), row]
    plan = prepared.inspection["plan"]
    assert row["strategy"]["ir"] == plan["strategy"]["ir"]
    assert row["strategy"] == (value.wire() if edited or name == "registered" else plan["strategy"])
    calls = [
        encode(
            dict(
                op="paper",
                operation="run",
                world="paper",
                subject="ann",
                run="R7",
                artifact="K1",
                plan=plan,
                dag=form,
            )
        )
        for form in variants
    ]
    return calls


def execute(meter, payload):
    request = decode(payload)
    body = parse(request["dag"], meter)
    if body.plan() != request["plan"]:
        raise ValueError("plan mismatch")
    return meter(
        "strategyReplay", strategy=body.strategy, recording=body.recording, evaluation="incremental"
    )


def measure(kernel, name, edited, pairs):
    packets_by_arm = packets(kernel, name, edited)
    expected = execute(kernel, packets_by_arm[0])
    verify(name, expected["rows"], edited=edited)
    for _ in range(4):
        for packet in packets_by_arm:
            assert execute(kernel, packet) == expected
    samples = [[], []]
    with tempfile.TemporaryFile() as log:
        for pair in range(pairs):
            for arm in (pair % 2, 1 - pair % 2):
                meter = Meter(kernel, False)
                start = perf_counter_ns()
                reply = execute(meter, packets_by_arm[arm])
                if reply != expected:
                    raise ValueError((name, edited, pair, arm))
                log.write(
                    encode(
                        [
                            pair,
                            arm,
                            len(packets_by_arm[arm]),
                            meter.sent,
                            meter.received,
                            len(reply["rows"]),
                            perf_counter_ns() - start,
                        ]
                    )
                    + b"\n"
                )
                log.flush()
                samples[arm].append(
                    (perf_counter_ns() - start, meter.calls, meter.sent, meter.received)
                )

    def stats(arm):
        points = samples[arm]
        costs = [t for t, *_ in points]
        return dict(
            **summarize(points),
            total_ns=sum(costs),
            worst_ns=max(costs),
            packet_bytes=len(packets_by_arm[arm]) * pairs,
        )

    return dict(
        name=name,
        edited=edited,
        events=len(expected["rows"]),
        same=True,
        original=stats(0),
        checked=stats(1),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=512)
    args = parser.parse_args()
    if args.pairs < 1 or not __debug__:
        parser.error("Use positive pairs and enable assertions.")
    with Kernel(Path(os.environ["QMTL_KERNEL"])) as kernel:
        results = [
            measure(kernel, name, change, args.pairs)
            for name in ("A", "M", "registered")
            for change in (False, True)
        ]
    print(
        json.dumps(
            dict(
                pairs=args.pairs,
                python=platform.python_version(),
                platform=platform.platform(),
                results=results,
            ),
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
