"""Build recordings and independent assertions from the pinned strategy examples."""

from copy import deepcopy
import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"
CASE = json.loads((FIXTURES / "strategy.json").read_bytes())
DATA = CASE["input"]
EXPECTED = CASE["expected"]
DEFINITIONS = DATA["definitions"]
REPLAY = DATA["replay"]


def stamp(t):
    return [t, t, t]


def quote(market, seq, at, bid, ask):
    return dict(type="quote", session="session", market=market, seq=seq, at=stamp(at), bid=bid, ask=ask)


def quotes():
    r = REPLAY
    return [
        quote("X", i, r["first_ms"] + (i - r["first_seq"]) * r["step_ms"], r["bid"], r["ask"])
        for i in range(r["first_seq"], r["last_seq"] + 1)
    ]


def fill(at):
    row = REPLAY["fill"]
    return dict(
        type="fill",
        id=row["id"],
        market="X",
        order=row["on_order"],
        at=stamp(at),
        lots=row["lots"],
        conditional=True,
    )


def bar(at, revision, final, close):
    return dict(
        type="bar", at=stamp(at), market="X", revision=revision, final=final, hlc=[close, close, close]
    )


def config():
    r = REPLAY
    return dict(
        cut=r["first_ms"],
        inventory=r["inventory"],
        capacity=r["capacity"],
        first_order=int(r["order"][1:]),
        max_age=100,
        policy_end=10**8,
    )


def recording(events, *, history=True):
    h = DATA["history"]
    bars = (
        [
            dict(
                at=stamp(h["last_end_ms"] - k * h["interval_ms"]),
                revision=h["revision"],
                final=True,
                hlc=[h["high"], h["low"], h["high"]],
            )
            for k in reversed(range(h["length"]))
        ]
        if history
        else []
    )
    return dict(schema=1, config=config(), history=bars, events=events)


def alarm(at, ident):
    return dict(type="timer", id=ident, at=stamp(at))


def main_case():
    first, *rest = quotes()
    notices = [fill(t) for t in REPLAY["fill"]["notices_ms"]]
    return recording([first, *notices, *rest, alarm(REPLAY["expiry_ms"], REPLAY["last_seq"])])


def registered():
    definition = deepcopy(DEFINITIONS["B1"])
    definition["ports"].append(["signal", "observed.signal", "ticks"])
    definition["decision"]["filter"] = deepcopy(DATA["registered"])
    return definition


def cross_case(order):
    c = DATA["cross"]
    events = [*c["seed"], *(c["updates"][i] for i in order), c["late"]]
    return recording([quote(*row) for row in events], history=False)


def bar_case():
    return recording([bar(*row) for row in DATA["bar"]["events"]], history=False)


def signal_case(ticks):
    signal = (
        [] if ticks is None else [dict(type="signal", at=stamp(0), version=1, ticks=ticks, expires=10)]
    )
    return recording([*signal, quotes()[0]])


def assert_replay(result, expected):
    rows = result["rows"]
    state = result["state"]
    applied = [r for r in rows if r["event"]["type"] == "quote"]
    assert len(applied) == expected["quotes"]
    assert [r["event"] for r in applied] == quotes()
    assert sum(r["judged"] for r in rows[:-1]) == expected["decisions_before_expiry"]
    assert state["inventory"] == expected["inventory"] == rows[-1]["inventory"]
    assert rows[-1]["used"] == expected["fills"]
    assert [r["command"] for r in rows if r["command"] is not None] == expected["commands"]
    assert sum(r["intent"] == "withdraw" for r in rows) == expected["expired"]
    assert sum(r["intent"] == "duplicate" for r in rows) == expected.get("duplicate_notice", 0)
    if "intents" in expected:
        assert [r["intent"] for r in rows[:4]] == expected["intents"]
        assert rows[-2]["timer"] == expected["timer"]
    assert state["timer"] is None
    assert state["quotes"] == []
    return rows


def modified(base, variant):
    section, k, v = variant
    draft = deepcopy(base)
    if section in {"schema", "duplicate_alias", "unknown"}:
        draft[k] = v
    elif section in {"input", "unit"}:
        row = next(r for r in draft["ports"] if r[0] == k)
        row[1 if section == "input" else 2] = v
    elif section in {"operator", "implementation"}:
        draft["decision"][k] = v
    elif section == "trigger":
        draft["triggers"][draft["triggers"].index(k)] = v
    else:
        raise AssertionError(section)
    return draft


if __name__ == "__main__":
    print(json.dumps(main_case(), separators=(",", ":")))
