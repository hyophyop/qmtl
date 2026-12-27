"""Compare the same recorded transitions in two persistent local kernel processes.

Logs include encoded request and reply lengths, per-call duration and a row check.
The total also covers the comparison and log flush. No Gateway, exchange or order.
"""

import argparse
import json
import math
import platform
import statistics
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from qmtl_runtime.catalog import example
from qmtl_runtime.kernel import Kernel

from examples.python.composition import rules


def age_sample(count):
    from .bar_age_cases import candle, declaration, tape, verify

    data = tape()
    if count == 2:
        return declaration(), data, verify
    # Hold the same 512-bar window through the inclusive boundary.
    data["history"] = [candle(t, t, t, 1, True, 11, 3, 6) for t in range(-511 * 60_000, 1, 60_000)]
    price = data["events"][0]
    data["events"] = [{**price, "seq": n + 41, "at": [61_906 + n] * 3} for n in range(96)]

    def verify_long(rows):
        assert len(rows) == 96
        assert [row["intent"] for row in rows] == ["empty"] + ["bid"] * 94 + ["unavailable"]
        for n, row in enumerate(rows):
            (window,) = row["bar_windows"]
            assert window["age_ms"] == 61906 + n and window["count"] == 512
            assert window["width"] == (8 if n < 95 else None)
            assert row["private"]["version"] == min(n + 1, 95)

    return declaration(count=512), data, verify_long


def samples(label, mode, pairs, kernels):
    if label in ("bar_age", "long_window"):
        strategy, tape, verify = age_sample(512 if label == "long_window" else 2)
    elif label == "reactions":
        from .reaction_cases import declaration, verify
        from .reaction_cases import tape as recording

        strategy, tape = declaration(), recording()
    else:
        strategy = rules()[2].wire()
        tape = example(gap=False)
        q = tape["events"][0]
        tape["events"] = [
            {**q, "seq": n + 41, "ask": 8 if n % 5 == 2 else 9, "at": [n] * 3} for n in range(96)
        ]

    def run(i):
        return kernels[i].exchange(
            "strategyReplay", strategy=strategy, recording=tape, evaluation=mode[i]
        )

    ref = run(0)
    rows = ref.value["rows"]
    if label != "composition":
        verify(rows)
    else:
        assert len(rows) == 96 and rows[-1]["private"]["version"] == 96
    for _ in range(7):
        for i in (0, 1):
            assert run(i).value == ref.value
    timings = [[], []]
    sent = [0, 0]
    received = [0, 0]
    with tempfile.TemporaryFile(mode="w+") as log:
        for n in range(pairs):
            for i in (n % 2, 1 - n % 2):
                start = time.perf_counter_ns()
                result = run(i)
                if result.value != ref.value:
                    raise ValueError((n, i))
                sent[i] += result.request_bytes
                received[i] += result.response_bytes
                print(
                    n,
                    i,
                    result.request_bytes,
                    result.response_bytes,
                    len(result.value["rows"]),
                    time.perf_counter_ns() - start,
                    file=log,
                    flush=True,
                )
                timings[i].append(time.perf_counter_ns() - start)

    def summarize(i):
        x = sorted(timings[i])
        return dict(
            request=sent[i],
            reply=received[i],
            total=sum(x),
            p=[x[math.ceil(f * pairs) - 1] for f in (0.50, 0.95, 0.99)],
            worst=max(x),
        )

    return dict(
        test=label,
        mode=mode,
        pairs=pairs,
        events=len(rows),
        unit="ns",
        reference=summarize(0),
        candidate=summarize(1),
        median_delta=statistics.median(b - a for a, b in zip(*timings, strict=True)),
        same=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kernel", type=Path)
    p.add_argument("--before", type=Path)
    cases = p.add_mutually_exclusive_group()
    for case in ("reactions", "bar_age", "long_window"):
        cases.add_argument(
            "--" + case.replace("_", "-"), action="store_const", dest="case", const=case
        )
    p.set_defaults(case="composition")
    p.add_argument("--pairs", type=int, default=512)
    args = p.parse_args()
    if not __debug__ or args.pairs < 1:
        raise ValueError("Run positive pairs with assertions enabled.")
    with ExitStack() as stack:

        def open_kernel(path):
            return stack.enter_context(Kernel(path.resolve()))

        kernels = [open_kernel(args.before or args.kernel), open_kernel(args.kernel)]
        mode = ["incremental" if args.before else "reference", "incremental"]
        print(
            json.dumps(
                dict(
                    platform=platform.platform(),
                    python=platform.python_version(),
                    **samples(args.case, mode, args.pairs, kernels),
                )
            )
        )


if __name__ == "__main__":
    main()
