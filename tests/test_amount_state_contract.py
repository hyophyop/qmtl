"""Reconstruct old-state decisions from received events and the independent fill record."""

import json
from pathlib import Path

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "amount_state.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
BASE = json.loads((ROOT / DATA["base"]).read_bytes())


def test_previous_values_survive_repricing_and_expire_selectively():
    prices = {seq: (bid, ask) for seq, bid, ask in DATA["quotes"]}
    version, armed, clip, held, last, trail = WANT["initial"]
    base = BASE["expected"]["rows"]
    events = BASE["input"]["events"]
    current, changed, intents, orders = [], [], [], []
    edited = trail
    for n, (event, applied) in enumerate(zip(events, base, strict=True), 1):
        intent, _, _, _, _, inventory, _, command = applied
        if intent == "withdraw":
            version += 1
            armed, clip, last = False, 1, 0
        elif intent in {"empty", "bid"}:
            fill = event[0] == "fill"
            if not fill:
                assert event[0] == "quote"
                _, _, seq, bid, ask = event
                bid, ask = prices.get(seq, (bid, ask))
            post = not fill and armed and held <= inventory
            assert intent == ("bid" if post else "empty")
            if post:
                assert command[1:] == ["new", "X", last, clip]
                assert bid == 5 and last == 4
            version += 1
            trail, edited = last, last + 1
            held, clip = inventory, 2
            if not fill:
                armed, last = ask - bid >= 5, bid
        if command:
            orders.append([n, command])
        current.append([version, armed, clip, held, last, trail])
        changed.append(edited)
        intents.append(intent)
    assert current == WANT["states"]
    assert changed == WANT["edited_trail"]
    assert intents == WANT["intent"]
    assert orders == WANT["commands"]
    assert WANT["compare"] == ["complete", len(current), None, 1, None, None]


def test_unavailable_writes_and_overflow_are_distinct():
    assert WANT["missing_first"] == [*WANT["states"][0], DATA["unready"][1][1]]
    _, _, add = DATA["overflow"]
    assert add == ["add@1", ["previous", "last", "ticks"], ["ticks", 2**63 - 1]]
    previous = [WANT["initial"], *WANT["states"]]
    assert (
        next(i for i, row in enumerate(previous, 1) if row[4] + add[2][1] >= 2**63)
        == WANT["overflow_at"]
    )


def test_slot_units_and_negotiation():
    rule = DATA["declaration"]["decision"]
    updates = rule["updates"]
    assert [name for name, _, _ in updates] == ["armed", "clip", "held", "last", "trail"]
    assert [initial for _, initial, _ in updates] == [
        False,
        ["lots", 1],
        ["lots", 0],
        ["ticks", 0],
        ["ticks", -1],
    ]
    assert rule["reset_on_expiry"] == ["armed", "clip", "last"]
    assert updates[-1][2] == ["previous", "last", "ticks"]
    feature, position = WANT["features"][-1]
    i = next(i for i, row in enumerate(updates) if type(row[1]) is list)
    assert (feature, position) == ("strategy-amount-state@1", f"/decision/updates/{i}/1")
    assert len({row[0] for row in WANT["invalid"]}) == len(WANT["invalid"]) == 10
