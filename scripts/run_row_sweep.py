"""Compare readers on the same representative rows without retaining private run IDs."""

from hashlib import sha256

from qmtl import Failure
from qmtl.session import _validated_run

BOUNDARIES = (
    None, True, False, 0, 1, 1.0, -1, 1 << 64, -(2**63) - 1,
    [], {}, "", "_-", "X", "X#", "한글", "a" * 81,
)
FIELDS = (
    "judged", "automatic", "intent", "market", "bid", "target", "partial",
    "lots", "reason", "missing", "blocked", "command", "private",
)


def changes(record):
    for key in record:
        yield {k: v for k, v in record.items() if k != key}
        for value in BOUNDARIES:
            yield {**record, key: value}


def variants(row):
    yield row
    for key in ("event", "private"):
        if key in row:
            for value in changes(row[key]):
                yield {**row, key: value}
    if "private" in row:
        for cells in changes(row["private"]["values"]):
            yield dict(row, private=dict(row["private"], values=cells))
    fields = {key: row[key] for key in FIELDS if key in row}
    rest = {key: value for key, value in row.items() if key not in fields}
    for changed in changes(fields):
        yield {**rest, **changed}
    for key in FIELDS:
        if key not in row:
            yield {**row, key: True}


def sweep(name, request, reply):
    receipt = reply["receipt"]
    progress = reply["progress"]
    rows = progress["rows"]
    seen, outcomes = set(), bytearray()
    for i, row in enumerate(rows):
        shape = (
            row["intent"], row["event"]["type"], row["judged"],
            bool(row.get("blocked")), bool(row["command"]), i == len(rows) - 1,
        )
        if shape in seen:
            continue
        seen.add(shape)
        copy = list(rows)
        for candidate in variants(row):
            copy[i] = candidate
            value = dict(reply, progress=dict(progress, rows=copy))
            try:
                _validated_run(value, request, receipt["project"])
            except Failure as error:
                assert error.code == "invalid_response"
                outcomes.append(0)
            else:
                outcomes.append(1)
    return dict(
        case=name,
        action=receipt["action"],
        shapes=len(seen),
        observations=len(outcomes),
        accepted=sum(outcomes),
        digest=sha256(outcomes).hexdigest(),
    )
