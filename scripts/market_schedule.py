"""Predeclared replay loads. A copy keeps its delay and per-path FIFO order."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from .latency_inputs import LOAD
from .market_pairs import Event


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


def releases(load: str) -> list[int]:
    period = LOAD["normal"]["period_us"]
    if load == "burst":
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


def rotation(events, opening_us):
    scores = [median(lag(event, p) for event in events[:40]) for p in (1, 2)]
    slot = 1 if scores[0] > scores[1] else 2
    return dict(slot=slot, observed_us=scores, open_us=opening_us["3"], new_path=3)


def build(arm: Arm, load: str, events: list[Event], opening_us: dict) -> Schedule:
    due = releases(load)
    if len(events) < len(due):
        raise ValueError("short recording")
    swap = rotation(events, opening_us) if arm.replace else None
    lost = []
    steps = []
    generation = {i: 1 for i in range(1, arm.paths + 1)}
    prior = {}
    for index, t in enumerate(due):
        event = events[index]
        available = False
        for slot in generation:
            physical = slot
            if load == "disconnect":
                if index == 120 or (index == 40 and slot == 1):
                    steps.append(Step(t, index, -2, slot, generation[slot], "lost", slot))
                if 120 <= index < 125 or (40 <= index < 60 and slot == 1):
                    continue
                if index == 125 or (index == 60 and slot == 1):
                    generation[slot] += 1
                    steps.append(Step(t, index, -1, slot, generation[slot], "open", slot))
            if swap and index >= 40 and slot == swap["slot"]:
                physical = swap["new_path"]
                ready = due[40] + swap["open_us"]
                if index == 40:
                    steps.append(Step(t, index, -2, slot, generation[slot], "lost", slot))
                    generation[slot] += 1
                    steps.append(Step(ready, index, -1, slot, generation[slot], "open", physical))
                if t + lag(event, physical) < ready:
                    continue
            key = (slot, generation[slot])
            release = max(t + lag(event, physical), prior.get(key, 0))
            prior[key] = release
            steps.append(
                Step(
                    release,
                    index,
                    event.copies[physical].order,
                    slot,
                    generation[slot],
                    "data",
                    physical,
                )
            )
            available = True
        if not available:
            lost.append(index)
    steps.sort(key=lambda step: (step.due, step.index, step.order, step.slot))
    return Schedule(due, steps, lost, swap)
