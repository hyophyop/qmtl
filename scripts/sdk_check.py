"""Offline verification of the paired SDK population. No order deadline applies."""

from collections import defaultdict
from math import isfinite

from qmtl_runtime.transport import encode

from scripts.forecast_cases import check_chain, digest
from scripts.latency_metrics import distribution
from scripts.sdk_overlap import LOOPS, ORDER, PERIOD, QUOTES
from scripts.study_cost import expected_reports
from scripts.study_probe import requests


def check(record, order=ORDER):
    check_chain(record["chain"], record["artifact"])
    reports = expected_reports(record["chain"])
    expected = [digest(reports)] * LOOPS
    results = defaultdict(lambda: defaultdict(list))
    last = 0
    sizes = {
        f"{op}/{kind}": [
            len(encode(dict(op=op, request_id="example-" + kind))),
            len(encode(dict(ok=True, value=answer))),
        ]
        for (op, kind), answer in zip(requests(), reports, strict=True)
    }
    for sample, label in zip(
        record["samples"], (k for order_ in order for k in order_), strict=True
    ):
        start = sample["start"]
        writes = sample["writes"]
        if len(sample["load"]) != 3 or any(not isfinite(v) or v < 0 for v in sample["load"]):
            raise ValueError("invalid host load")
        if sample["mode"] != label or sample["answers"] != expected or start <= last:
            raise ValueError("wrong SDK sample or answer")
        if sample["flags"] != ["wal", 1 if label == "process_wal" else 2, 1]:
            raise ValueError("different writer policy")
        if len(writes) != (0 if label == "idle" else QUOTES):
            raise ValueError("incomplete independent recording")
        out = results[label]
        committed = start
        for i, (begin, end, used) in enumerate(writes):
            if begin < max(committed, start + i * PERIOD) or end < begin or used < 0:
                raise ValueError("invalid writer schedule")
            out["commit"].append(end - begin)
            committed = end
        last = start
        spans = sample["spans"]
        for (op, kind), row in zip(list(requests()) * LOOPS, spans, strict=True):
            begin, end, used, log = row
            if not last <= begin < end or used < 0:
                raise ValueError("nonmonotonic SDK timing")
            last = begin
            for name, (phase, a, b, c, *_) in zip(["request", "headers", "read"], log, strict=True):
                if phase != name or not last <= a <= b <= end or c < 0:
                    raise ValueError("overlapping client phases")
                out[name].append(b - a)
                last = b
            last = end
            key = f"{op}/{kind}"
            pair = [log[0][4], log[2][4]]
            if sizes[key] != pair:
                raise ValueError("different SDK request volume")
            delta = end - begin
            out["all"].append(delta)
            out[op].append(delta)
            out["cpu"].append(used)
            overlaps = sum(max(0, min(end, b) - max(begin, a)) for a, b, _ in writes)
            if overlaps > delta:
                raise ValueError("impossible overlap")
            out["coincident" if overlaps else "apart"].append(delta)
            _, send, headers, *_ = log[1]
            out["headers_overlap"].append(
                sum(max(0, min(headers, b) - max(send, a)) for a, b, _ in writes)
            )
        out["drain"].append(last - spans[0][0])
        last = max(last, committed)
    return dict(
        bodies=sizes,
        groups={
            k: {name: distribution(rows) for name, rows in pairs.items()}
            for k, pairs in results.items()
        },
    )
