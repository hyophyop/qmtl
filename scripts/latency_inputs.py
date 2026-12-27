"""Predeclared causal inputs and independent send denominators for kernel trials."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .dispatch_cases import case
from .latency_io import wire
from .strategy_cases import alarm, main_case, quote, recording, stamp

LOAD, EXPECTED = case("strategy_load")
PEAK_US = 1796119551752000
WINDOW_US = 10_000_000


@dataclass(frozen=True)
class Tape:
    name: str
    data: dict
    schedule: tuple[int, ...]
    required: dict[int, list]
    definition: str = "B1"
    quote_checks: tuple[dict, ...] = ()

    def spec(
        self,
        sdk,
        *,
        mode="direct",
        evaluation="incremental",
        layout="one",
        stalls=(),
        force=False,
        sync=False,
        speed=1,
    ):
        events = self.data["events"]
        if len(self.schedule) != len(events) or not events or speed <= 0:
            raise ValueError("invalid schedule")
        return {
            "mode": mode,
            "capacity": LOAD["burst"]["capacity"],
            "strategy": sdk[self.definition],
            "recording": {**self.data, "events": []},
            "layout": layout,
            "evaluation": evaluation,
            "stalls_us": stalls,
            "schedule_ns": [n // speed for n in self.schedule],
            "events": [wire(row).decode() for row in events],
            "force": force,
            "sync": sync,
        }


def b1():
    data = main_case()
    times = tuple(e["at"][1] * 1_000_000 for e in data["events"])
    return Tape("b1", data, times, {0: ["O8", "new", "X", 4, 1]})


def quotes_at(name, schedule, *, inventory=1, capacity=6):
    events = [quote("X", 41 + i, t // 1_000_000, 4, 9) for i, t in enumerate(schedule)]
    data = recording(events)
    data["config"].update(inventory=inventory, capacity=capacity)
    required = {0: ["O8", "new", "X", 4, 1]} if inventory < 2 and capacity > 0 else {}
    return Tape(name, data, tuple(schedule), required)


def normal(n=None):
    params = LOAD["normal"]
    count = n or params["length"]
    return quotes_at("normal", [i * params["period_us"] * 1000 for i in range(count)])


def operation(extension):
    """Match a nonjudging prefix and 200 quotes. Zero signal preserves the five-tick edge."""
    tape = normal()
    prefix = (
        dict(type="signal", at=stamp(0), version=1, ticks=0, expires=tape.schedule[-1] // 1_000_000 + 1)
        if extension
        else dict(type="restore", at=stamp(0))
    )
    data = {**tape.data, "events": [prefix, *tape.data["events"]]}
    return Tape(
        "registered" if extension else "builtin",
        data,
        (0, *tape.schedule),
        {i + 1: command for i, command in tape.required.items()},
        "registered" if extension else "B1",
    )


def control():
    params = LOAD["control"]
    events, required = [], {}
    for i in range(params["length"]):
        ms = i * params["period_us"] // 1000
        seq = 41 + i
        order = f"O{8 + 2 * i}"
        required[len(events)] = [order, "new", "X", 4, 1]
        required[len(events) + 1] = [f"C{9 + 2 * i}", "cancel", order]
        events.extend(
            [
                quote("X", seq, ms, 4, 9),
                alarm(ms + 100, seq),
                {"type": "cancel_final", "id": f"C{9 + 2 * i}", "at": stamp(ms + 110), "cumulative": 0},
            ]
        )
    return Tape("control", recording(events), tuple(e["at"][1] * 1_000_000 for e in events), required)


def burst():
    params = LOAD["burst"]
    times = [0] * params["simultaneous"]
    times.extend(
        (i + 1) * LOAD["normal"]["period_us"] * 1000 for i in range(params["subsequent_normal"])
    )
    return quotes_at("burst", times)


def actions(cycles=500):
    """Every four inputs require open, amendment, cancel and final acknowledgement."""
    events, required = [], {}
    for i in range(cycles):
        n = 8 + i * 3
        seq = 41 + i * 3
        ms = i * 4
        order = f"O{n}"
        required[ms] = [order, "new", "X", 4, 1]
        required[ms + 1] = [f"M{n + 1}", "amend", order, 5]
        required[ms + 2] = [f"C{n + 2}", "cancel", order]
        events.extend(
            [
                quote("X", seq, ms, 4, 9),
                quote("X", seq + 1, ms + 1, 5, 10),
                quote("X", seq + 2, ms + 2, 5, 7),
                dict(type="cancel_final", at=stamp(ms + 3), id=f"C{n + 2}", cumulative=0),
            ]
        )
    return Tape(
        "actions", recording(events), tuple(i * 1_000_000 for i in range(len(events))), required
    )


def market(path: Path):
    """Retain file order. Replay numbers are local, never exchange sequences."""
    events, times = [], []
    previous = None
    for line in path.read_text().splitlines():
        idx, us, ask_size, ask, bid, bid_size = map(int, line.split())
        age = us - PEAK_US
        if not 0 <= age < WINDOW_US or (previous is not None and idx != previous + 1):
            raise ValueError(f"{path}: invalid capture or order")
        previous = idx
        q = quote("X", idx, age // 1000, bid, ask)
        q["sizes"] = [bid_size, ask_size]
        events.append(q)
        times.append(1000 * age)
    data = recording(events)
    data["config"]["inventory"] = 2
    return Tape(path.name, data, tuple(times), {}, "B")
