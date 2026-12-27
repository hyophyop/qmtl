"""Predeclared replay loads. A copy keeps its delay and per-path FIFO order."""

from __future__ import annotations

import json
from dataclasses import dataclass
from statistics import median

from .latency_inputs import LOAD
from .market_capture import ARCHIVE
from .market_pairs import Event

REVISION = ARCHIVE / "replay-v2.json"
POLICY = json.loads(REVISION.read_bytes())
PREFIX = POLICY["rotation"]["prefix"]


@dataclass(frozen=True, slots=True)
class Arm:
    name: str
    paths: int
    shards: int = 1
    readers: int = 1
    shared: bool = True
    replace: bool = False


def arms(replicas):
    return [Arm(str(n), n) for n in replicas] + [
        Arm("shards", 4, shards=3),
        Arm("split", 4, readers=2, shared=False),
        Arm("shared", 4, readers=2),
        Arm("replace", 2, replace=True),
    ]


def matrix(spec):
    for repeat, order in enumerate(spec["order"]):
        for load in spec["loads"]:
            cells = arms(order)
            # A replacement trial isolates the handover from the failure treatment.
            if load == "disconnect":
                cells = cells[: len(order)]
            if repeat % 2:
                cells = cells[len(order) :][::-1] + cells[: len(order)]
            for arm in cells:
                yield repeat, load, arm
        extra = [Arm("4", 4), Arm("shards", 4, shards=3)]
        for arm in reversed(extra) if repeat % 2 else extra:
            yield repeat, "hotspot", arm


def releases(load: str) -> list[int]:
    period = LOAD["normal"]["period_us"]
    if load in ("burst", "hotspot"):
        return [0] * LOAD["burst"]["simultaneous"] + [
            i * period for i in range(1, LOAD["burst"]["subsequent_normal"] + 1)
        ]
    if load not in ("normal", "disconnect"):
        raise ValueError(load)
    return [i * period for i in range(LOAD["normal"]["length"])]


@dataclass(frozen=True, slots=True)
class Step:
    due: int
    index: int
    order: int
    slot: int
    generation: int
    action: str
    path: int


@dataclass(frozen=True, slots=True)
class Schedule:
    due: list[int]
    steps: list[Step]
    unavailable: list[int]
    replacement: dict | None


def lag(event: Event, path: int) -> int:
    return event.copies[path].received - min(copy.received for copy in event.copies.values())


def rotation(prefix: list[tuple[int, int]]) -> tuple[int, list[float]]:
    """Scores can only see the receipts of the two currently subscribed routes."""
    if len(prefix) != PREFIX:
        raise ValueError("missing paired prefix")
    scores = [median(pair[index] - min(pair) for pair in prefix) for index in (0, 1)]
    return (1 if scores[0] > scores[1] else 2), scores


def handover(steps: list[Step], due, events, opening):
    pairs = [(e.copies[1].received, e.copies[2].received) for e in events[:PREFIX]]
    slot, scores = rotation(pairs)
    last = max(s.due for s in steps if s.index < PREFIX)
    cut = max(due[PREFIX], last)
    ready = cut + opening["3"]
    kept = [s for s in steps if s.slot != slot or s.index < PREFIX or s.due < cut]
    kept += [
        Step(cut, PREFIX, -2, slot, 1, "lost", slot),
        Step(ready, PREFIX, -1, slot, 2, "open", 3),
    ]
    prior = ready
    for i, t in enumerate(due):
        if t >= ready:
            prior = max(prior, t + lag(events[i], 3))
            kept.append(Step(prior, i, events[i].copies[3].order, slot, 2, "data", 3))
    evidence = dict(
        slot=slot, observed_us=scores, decision_us=cut, open_us=opening["3"], new_path=3
    )
    return kept, evidence


def build(arm: Arm, load: str, events: list[Event], opening_us: dict) -> Schedule:
    due = releases(load)
    if len(events) < len(due):
        raise ValueError("short recording")
    swap = None
    lost = []
    steps = []
    generation = {i: 1 for i in range(1, arm.paths + 1)}
    prior = {}
    for index, t in enumerate(due):
        event = events[index]
        available = False
        for slot in generation:
            if load == "disconnect":
                if index == 120 or (index == 40 and slot == 1):
                    steps.append(Step(t, index, -2, slot, generation[slot], "lost", slot))
                if 120 <= index < 125 or (40 <= index < 60 and slot == 1):
                    continue
                if index == 125 or (index == 60 and slot == 1):
                    generation[slot] += 1
                    steps.append(Step(t, index, -1, slot, generation[slot], "open", slot))
            key = (slot, generation[slot])
            release = max(t + lag(event, slot), prior.get(key, 0))
            prior[key] = release
            steps.append(
                Step(
                    release,
                    index,
                    event.copies[slot].order,
                    slot,
                    generation[slot],
                    "data",
                    slot,
                )
            )
            available = True
        if not available:
            lost.append(index)
    if arm.replace:
        if arm.paths != 2 or load not in ("normal", "burst"):
            raise ValueError("unsupported rotation")
        steps, swap = handover(steps, due, events, opening_us)
    steps.sort(key=lambda step: (step.due, step.index, step.order, step.slot))
    return Schedule(due, steps, lost, swap)
