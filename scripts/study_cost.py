"""Reconstruct the time and Gateway-DAG body sizes of a warm research session."""

from __future__ import annotations

from qmtl_runtime.transport import encode
from .forecast_cases import check_chain, digest
from .latency_metrics import distribution

OPS = ("lookup", "resume", "trace")
KINDS = ("fit", "forecast", "grade")


def bodies(chain, candidate):
    for op in OPS:
        previous = []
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
                    op="study",
                    operation="confirm",
                    **identity,
                    expected=digest([submission, outcome]),
                )
                if previous:
                    query["parents"] = previous[0] if kind == "forecast" else digest(previous)
                previous.append(query["expected"])
                outcome = {"result": outcome["result"]}
            else:
                query = dict(
                    op="study", operation="trace" if op == "trace" else "lookup", **submission
                )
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


def admissions(proof, build):
    """Account for each independent permission check, including HTTP framing."""
    rows = proof["admissions"]
    queries, replies = [], []
    for op in OPS:
        for kind in KINDS:
            receipt = proof["chain"][kind]
            who = receipt["progress"]["trace"]["binding"]["subject"]
            for action in ("lookup", kind if op == "resume" else "lookup", "lookup", "lookup"):
                query = dict(op="admit", subject=who, world="research", action=action)
                grant = {**receipt["grant"], "action": action}
                queries.append(len(encode(query)))
                replies.append(len(encode(dict(ok=True, value=grant))))
    for batch in (rows, proof["occupied"]):
        if len(batch) != len(queries) or any(
            not isinstance(row, list) or len(row) != 4 or any(type(n) is not int for n in row)
            for row in batch
        ):
            raise ValueError("incomplete admission samples")
    opened, sent, headers, payload = zip(*rows, strict=True)
    if proof["occupied"] != [[1, *row[1:]] for row in rows]:
        raise ValueError("unexpected admission overflow")
    expected = [1] * len(rows)
    if build == "candidate":
        expected = [int(i in (0, 2)) for i in range(len(rows))]
    overhead = {n - body for n, body in zip(sent, queries, strict=True)}
    if (
        list(opened) != expected
        or list(payload) != replies
        or len(overhead) != 1
        or min(overhead) <= 0
        or len(set(headers)) != 1
        or min(headers) <= 0
    ):
        raise ValueError("unexpected admission traffic")
    received = sum(headers) + sum(payload)
    return dict(
        requests=len(rows),
        connections=sum(opened),
        overflow_connections=len(proof["occupied"]),
        sent=sum(sent),
        received=received,
        total=sum(sent) + received,
    )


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
    results = {
        k: dict(body=volumes[k], admissions=admissions(raw["volumes"][k], k), **metrics(groups))
        for k, groups in samples.items()
    }
    return dict(cycles=cycles, **results)
