"""Reconstruct the time and Gateway-DAG body sizes of a warm research session."""

from __future__ import annotations

from qmtl_runtime.transport import encode
from .forecast_cases import check_chain, digest
from .latency_metrics import distribution

OPS = ("lookup", "resume", "trace")
KINDS = ("fit", "forecast", "grade")


def bodies(chain, candidate):
    for op in OPS:
        for kind in KINDS:
            evidence = chain[kind]["progress"]
            outcome = {k: v for k, v in evidence.items() if k != "trace"}
            trace = evidence["trace"]
            binding = trace["binding"]
            identity = {k: binding[k] for k in ("world", "subject", "run")}
            submission = dict(
                **identity, artifact=binding["artifact"], plan=binding["plan"], dag=trace["input"]
            )
            if candidate:
                query = dict(
                    op="study", operation="confirm", **identity, expected=digest([submission, outcome])
                )
            else:
                query = dict(op="study", operation="trace" if op == "trace" else "lookup", **submission)
            if op == "trace" and not candidate:
                outcome["trace"] = dict(input=trace["input"], binding=binding)
            yield [len(encode(query)), len(encode(dict(ok=True, value=outcome)))]


def volume(proof, artifact, build):
    if proof["artifact"] != artifact:
        raise ValueError("SDK used a different build")
    chain = proof["chain"]
    check_chain(chain, artifact)
    rows = list(bodies(chain, build == "candidate"))
    if rows != proof["volumes"]:
        raise ValueError("unexpected study volume")
    sent = sum(tx for tx, rx in rows)
    received = sum(rx for tx, rx in rows)
    return dict(requests=len(rows), sent=sent, received=received, total=sent + received)


def expected_answers(chain):
    answers = []
    for op in OPS:
        for kind in KINDS:
            trace = chain[kind]
            grant = {**trace["grant"], "action": kind if op == "resume" else "lookup"}
            report = {k: v for k, v in trace["progress"].items() if op == "trace" or k != "trace"}
            answers.append(dict(receipt=trace["receipt"], grant=grant, progress=report))
    return digest(answers)


def metrics(groups):
    by_op = {op: [] for op in OPS}
    drains = []
    for sample in groups:
        drains.append(sample[-1][1] - sample[0][0])
        for i, (start, end) in enumerate(sample):
            by_op[OPS[i // len(KINDS)]].append(end - start)
    return dict(
        call_ns=distribution([n for samples in by_op.values() for n in samples]),
        drain_ns=distribution(drains),
        operations={k: distribution(v) for k, v in by_op.items()},
    )


def compare(raw, artifacts, order):
    volumes = {k: volume(raw["volumes"][k], v, k) for k, v in artifacts.items()}
    answers = {k: expected_answers(v["chain"]) for k, v in raw["volumes"].items()}
    samples = {k: [] for k in artifacts}
    last = 0
    cycles = []
    for index, block in enumerate(raw["blocks"], 1):
        if block["answers"] != answers[block["build"]]:
            raise ValueError("SDK answers changed")
        rows = block["times"]
        if len(rows) != len(KINDS) * len(OPS):
            raise ValueError("incomplete SDK burst")
        for start, end in rows:
            if type(start) is not int or type(end) is not int or not last <= start <= end:
                raise ValueError("invalid SDK clock")
            last = end
        samples[block["build"]].append(rows)
        if index % len(order) == 0:
            cycles.append({k: metrics(groups[-2:]) for k, groups in samples.items()})
    results = {k: dict(body=volumes[k], **metrics(groups)) for k, groups in samples.items()}
    return dict(cycles=cycles, **results)
