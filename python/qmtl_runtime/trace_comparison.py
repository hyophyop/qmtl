"""Compare observed paper prefixes without advancing either recording."""

from dataclasses import dataclass

from . import comparison_fields as evidence
from .transport import Failure

FEATURE = "trace-compare@1"
_COMMANDS = {"evaluate": "hypothetical", "simulate": "simulated"}
_DECISION = ("judged", "intent", "market", "target", "bid", "lots", "partial", "reason", "missing")


def identity(receipt: dict) -> dict:
    action = receipt["action"]
    if receipt["world"] != "paper" or action not in _COMMANDS:
        raise Failure("wrong_scope", stage="compare")
    return dict(
        run=receipt["run"],
        request_id=receipt["request_id"],
        graph=receipt["graph"],
        input=receipt["plan"]["input"],
        action=action,
        commands=_COMMANDS[action],
    )


@dataclass(frozen=True, slots=True)
class Observation:
    source: dict
    rows: tuple[dict, ...]
    complete: bool

    @classmethod
    def read(cls, receipt, progress):
        source = identity(receipt)
        if not isinstance(progress, dict):
            raise Failure("invalid_response", stage="compare")
        if progress.get("state") == "recovery_required":
            raise Failure("recovery_required", stage="recorded_prefix")
        rows = progress.get("rows", [] if progress.get("state") == "accepted" else None)
        complete = progress.get("complete")
        if (
            type(complete) is not bool
            or not isinstance(rows, list)
            or progress.get("trading") is not False
            or complete != (progress.get("stage") == "reconciled")
            or complete != (progress.get("state") == "complete")
            or not all(valid_row(row) for row in rows)
        ):
            raise Failure("invalid_response", stage="compare")
        return cls(source, tuple(rows), complete)

    def describe(self) -> dict:
        return dict(self.source, rows=len(self.rows), complete=self.complete)


def position(row):
    return dict(automatic=row["automatic"], event=row["event"]) if row is not None else None


def decision(row):
    return {key: row[key] for key in _DECISION if key in row}


def private(row):
    value = row.get("private")
    if (
        isinstance(value, dict)
        and type(value.get("version")) is int
        and value == {"version": 0, "values": {}}
    ):
        return None
    return value


def command(row):
    return row["command"]


AXES = {"decision": decision, "private": private, "command": command}


def valid_row(row):
    try:
        return (
            evidence.position(row)
            and evidence.decision(decision(row))
            and evidence.private(private(row))
            and evidence.command(row["command"])
        )
    except (KeyError, TypeError):
        return False


def compare(left: Observation, right: Observation) -> dict:
    first = dict.fromkeys(AXES)
    n = 0

    def result(status, timeline=None):
        return dict(
            left=left.describe(),
            right=right.describe(),
            aligned=n,
            status=status,
            timeline=timeline,
            first=first,
        )

    def stop(a, b):
        return result("misaligned", dict(row=n + 1, left=position(a), right=position(b)))

    if left.source["input"] != right.source["input"]:
        return result("different_input")
    for a, b in zip(left.rows, right.rows):
        if position(a) != position(b):
            return stop(a, b)
        n += 1
        for key, project in AXES.items():
            if first[key] is None:
                x, y = project(a), project(b)
                if x != y:
                    first[key] = dict(row=n, **position(a), left=x, right=y)

    if n < len(right.rows) and left.complete:
        return stop(None, right.rows[n])
    if n < len(left.rows) and right.complete:
        return stop(left.rows[n], None)
    return result("complete" if left.complete and right.complete else "prefix")
