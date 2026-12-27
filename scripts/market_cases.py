"""Construct an explicit X/Y recording from the independent contract."""

import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"
CASE = json.loads((FIXTURES / "market_review.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def message(row, source=None):
    market, key, t, x, y = row
    at = [t if source is None else source, t, t]
    if isinstance(key, int):
        return dict(type="quote", market=market, session="day", seq=key, at=at, bid=x, ask=y)
    return dict(type="fill", market=market, order=key, at=at, id=x, lots=y, conditional=False)


def sample():
    times = dict(DATA["original_times"])
    recording = dict(
        schema=1,
        history=[],
        config=dict(
            cut=0,
            inventory=DATA["opening"],
            capacity=DATA["capacity"],
            first_order=DATA["first_order"],
            max_age=100,
            policy_end=10000,
        ),
        events=[message(row, times.get(i)) for i, row in enumerate(DATA["events"], 1)],
    )
    strategy = json.loads((FIXTURES / "strategy.json").read_bytes())["input"]["definitions"]["M"]
    return dict(strategy=strategy, recording=recording, backfill=[])


def load_tape(name):
    """Independent price, alignment and order expectations for the fixed X/Y stream."""
    from .latency_inputs import LOAD, Tape

    pattern = DATA["load"]
    normal, burst = LOAD["normal"], LOAD["burst"]
    if name in ("control", "normal"):
        params = LOAD[name]
        times = [i * params["period_us"] for i in range(params["length"])]
    elif name in ("burst", "delayed"):
        times = [0] * burst["simultaneous"] + [
            (i + 1) * normal["period_us"] for i in range(burst["subsequent_normal"])
        ]
    else:
        raise ValueError(name)
    schedule = tuple(us * 1000 for us in times)
    events, checks, required, positions = [], [], {}, {}
    markets = sample()["strategy"]["markets"]
    first = DATA["first_order"]
    opening = f"O{first}"
    for i, us in enumerate(times):
        n, side = divmod(i, 2)
        m = markets[side]
        seq = pattern["seq"][side] + n
        bids = pattern["bids"][side]
        bid = bids[n % len(bids)]
        events.append(message([m, seq, us // 1000, bid, bid + pattern["spread"][side]]))
        positions[m] = seq
        ready = i > 0 and name != "control"
        price = pattern["bids"][0][n % 2]
        if ready and i == 1:
            required[i] = [opening, "new", markets[0], price, 1]
        elif ready and side == 0:
            required[i] = [f"M{first + n}", "amend", opening, price]
        checks.append(
            dict(
                judged=True,
                positions=[[market, pos] for market, pos in positions.items()],
                width=None,
                edge=2 if ready else None,
                intent="bid" if ready else "unavailable",
                blocked=None if ready else "alignment",
                reserved=int(ready),
                working=[opening, price, 1] if ready else None,
                inventory=DATA["opening"],
                partial=True if ready else None,
            )
        )
    counts = [
        len(events),
        sum(x["intent"] == "unavailable" for x in checks),
        sum(c[1] == "new" for c in required.values()),
        sum(c[1] == "amend" for c in required.values()),
        *positions.values(),
    ]
    if counts != WANT["load"][name]:
        raise ValueError(f"invalid input schedule or required writes for {name}")
    recording = sample()["recording"]
    recording["config"]["policy_end"] = times[-1] // 1000 + 1
    recording["events"] = events
    return Tape("review-" + name, recording, schedule, required, "M", tuple(checks))


def trials():
    pattern = DATA["load"]
    for name in pattern["paths"]:
        tape = load_tape(name)
        for sink in pattern["sinks"]:
            for i, sdk in enumerate(pattern["order"]):
                yield (
                    f"{name}-{sink}-{i}",
                    tape,
                    sdk,
                    dict(
                        mode=pattern["mode"],
                        sync=pattern["sync"],
                        force=True,
                        stalls=[pattern["stall_us"]] if name == "delayed" else [],
                        local_socket=sink == "socket",
                    ),
                )
