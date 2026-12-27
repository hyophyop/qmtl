"""Compare split and joined preflight on a running kernel. No service or order."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter_ns

from qmtl import Quotes
from qmtl.authoring import draft
from qmtl_runtime.authoring import prepare
from qmtl_runtime.catalog import EXAMPLES, example
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.permissions import INITIAL
from qmtl_runtime.transport import encode


@dataclass(frozen=True, slots=True)
class Context:
    project: str = "project"
    artifact: str = "K1"
    custody: str = "owner"


@dataclass(slots=True)
class Meter:
    kernel: Kernel
    split: bool
    calls: int = 0
    sent: int = 0
    received: int = 0

    def send(self, op, **params):
        r = self.kernel.exchange(op, **params)
        self.calls += 1
        self.sent += r.request_bytes + 1
        self.received += r.response_bytes
        return r.value

    def __call__(self, op, **params):
        if self.split and op == "recordingInputs":
            params["strategy"] = self.send("strategyPlan", strategy=params["strategy"])["logical"]
        return self.send(op, **params)


def summarize(samples):
    ordered = sorted(t for t, *_ in samples)

    def at(q):
        return round(ordered[(q * len(ordered) + 99) // 100 - 1] / 1000, 1)

    return dict(
        p50_us=at(50),
        p95_us=at(95),
        p99_us=at(99),
        calls=sum(n for _, n, *_ in samples),
        request=sum(sent for _, _, sent, _ in samples),
        response=sum(received for *_, received in samples),
    )


def measure(kernel: Path, pairs=512):
    graph = Quotes("X", 5, 12, 2, 1)
    context = Context()
    request = draft(graph, data="day1")

    def wire(body):
        return len(encode(dict(op="explain", world="paper", request_id="x" * 32, dag=body)))

    paths = {"split": [], "joined": []}
    with Kernel(kernel) as engine, TemporaryFile() as log:
        expected = prepare(context, "ann", INITIAL, engine, EXAMPLES, request, None)
        for i in range(pairs):
            for arm in ("split", "joined") if i % 2 == 0 else ("joined", "split"):
                meter = Meter(engine, arm == "split")
                start = perf_counter_ns()
                # Validate both the plan and the confirmation. No memoized grant.
                for _ in range(2):
                    observed = prepare(context, "ann", INITIAL, meter, EXAMPLES, request, None)
                    assert observed == expected
                    observed.verify(expected.inspection["confirmation"])
                    log.write(
                        encode(
                            [
                                arm,
                                meter.calls,
                                meter.sent,
                                meter.received,
                                observed.inspection["graph"],
                            ]
                        )
                        + b"\n"
                    )
                log.flush()
                paths[arm].append(
                    (perf_counter_ns() - start, meter.calls, meter.sent, meter.received)
                )
    return dict(
        pairs=pairs,
        inputs=expected.inspection["inputs"],
        sdk_explain_bytes=dict(
            named=wire(request), inline=wire(dict(request, source=example(gap=False)))
        ),
        **{key: summarize(rows) for key, rows in paths.items()},
    )


if __name__ == "__main__":
    print(json.dumps(measure(Path(os.environ["QMTL_KERNEL"])), sort_keys=True))
