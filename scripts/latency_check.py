"""Compare ordered inputs, decisions, final consumption and complete local writes."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import zip_longest

from .latency_inputs import Tape
from .latency_io import Raw


@dataclass(frozen=True)
class Difference:
    rule: str
    input: int
    consumer: str
    prior: dict | None
    expected: object
    observed: object


def compare(tape: Tape, spec: dict, raw: Raw) -> Difference | None:
    """Return the shortest failing prefix, preserving the original denominator."""
    events = tape.data["events"]
    roles = {"one": ("A",), "ingress": ()}.get(spec["layout"], ("A", "B"))
    proofs = iter(raw.proof)
    commands = iter(raw.commands)
    last = {}
    offset = raw.samples[0]["schedule"] - spec["schedule_ns"][0] if raw.samples else 0
    for i, (event, elapsed) in enumerate(zip_longest(events, raw.samples)):
        if event is None or elapsed is None or i != elapsed["i"]:
            return Difference("TIME-OBSERVATION", i, "ingress", None, event, elapsed)
        timeline = [
            elapsed[k] for k in ("schedule", "receipt", "relay", "dequeue", "reading", "decode")
        ]
        if timeline != sorted(timeline) or timeline[0] != offset + spec["schedule_ns"][i]:
            return Difference("TIME-OBSERVATION", i, "ingress", None, "scheduled monotone", timeline)
        previous = timeline[-1]
        consumers = elapsed["consumers"]
        if tuple(c["consumer"] for c in consumers) != roles:
            return Difference("PLAN-COMPUTE-PLACEMENT", i, "ingress", None, roles, consumers)
        for role, consumer in zip(roles, consumers, strict=True):

            def fault(rule, expected, actual):
                return Difference(rule, i, role, last.get(role), expected, actual)

            if consumer["frozen"] < timeline[-1]:
                return fault("TIME-OBSERVATION", "after decode", consumer)
            phases = [
                previous,
                *[consumer[k] for k in ("decision", "reservation", "consume", "encode", "log", "sync")],
            ]
            if consumer["frozen"] > consumer["decision"] or phases != sorted(phases):
                return fault("TIME-OBSERVATION", "ordered stages", consumer)
            proof = next(proofs, None)
            if (
                proof is None
                or (proof["consumer"], proof["input"]) != (role, i)
                or len(proof["frames"]) != 1
            ):
                return fault("TIME-OBSERVATION", (role, i, event), proof)
            frame = proof["frames"][0]
            if frame["event"] != event or frame["automatic"]:
                return fault("TIME-OBSERVATION", event, frame)
            if tape.definition == "registered" and frame["signal"] != 1:
                return fault("SDK-STRATEGY-IR", 1, frame)
            if tape.name in ("registered", "builtin") and i == 0 and frame["judged"]:
                return fault("SDK-STRATEGY-IR", "non-trigger", frame)
            if event["type"] == "quote":
                width = 12
                if (
                    not frame["judged"]
                    or frame.get("edge") != event["ask"] - event["bid"]
                    or frame.get("width") != width
                ):
                    return fault(
                        "DEC-QUOTE-INTENT",
                        {"spread": event["ask"] - event["bid"], "width": width},
                        frame,
                    )
                if frame["positions"] != [[event["market"], event["seq"]]]:
                    return fault("TIME-OBSERVATION", event, frame)
            required = tape.required.get(i)
            if frame["command"] != required or len(consumer["writes"]) != int(required is not None):
                return fault("EXEC-RESERVATION", required, frame)
            if tape.data["config"]["capacity"] == 0 and frame.get("blocked") != "insufficient_limit":
                return fault("EXEC-RESERVATION", "insufficient_limit", frame)
            if required is not None:
                expected = {"input": i, "consumer": role, "command": required}
                observed = next(commands, None)
                if expected != observed:
                    return fault("CAP-EXECUTION-ADAPTERS", expected, observed)
                write = consumer["writes"][0]
                phases.extend(write[k] for k in ("start", "first", "last"))
            phases.extend((consumer["end"], elapsed["end"]))
            if phases != sorted(phases):
                return fault("TIME-OBSERVATION", "complete in order", phases)
            last[role] = frame
            previous = consumer["end"]
    extra = next(proofs, None) or next(commands, None)
    if extra is not None:
        return Difference("EXEC-RESERVATION", len(events), "after", None, None, extra)
    return None
