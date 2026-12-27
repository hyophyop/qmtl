"""Independent D3 timeline. No SDK, core, service clock or network dependency."""

import json
from pathlib import Path

CASE = json.loads(Path("contracts/fixtures/bar_age.json").read_text())
DATA, WANT = CASE["input"], CASE["expected"]
PERIOD = 60_000


def select(history, at, age):
    required = at - at % PERIOD
    visible = {
        end: (version, hi, lo)
        for end, received, applied, version, final, hi, lo, _ in history
        if end <= required and received <= at and applied <= at and final
    }
    if not visible or (age is None and required not in visible):
        return ["no_close", None, None, None, None, required]
    end = max(visible)
    inspected = [end, visible[end][0], at - end]
    if age is not None and at - end > age:
        return ["expired", *inspected, None, required]
    window = []
    for n in range(DATA["count"]):
        close = end - PERIOD * n
        if close not in visible:
            return ["gap", *inspected, None, close]
        window.append(visible[close])
    ticks = max(x[1] for x in window) - min(x[2] for x in window)
    return ["ready", *inspected, ticks, None]


def evaluate(age):
    history = list(DATA["history"])
    previous, version, seen = DATA["slot"][1], 0, set()
    order = None
    rows, commands = [], []
    for i, (kind, *record) in enumerate(DATA["events"], 1):
        inspected = None
        if kind == "bar":
            history.append(record)
            intent = "no_trigger" if record[4] else "unconfirmed"
        elif record[0] in seen:
            intent = "duplicate"
        else:
            seq, _, at = record
            seen.add(seq)
            inspected = select(history, at, age)
            if inspected[0] != "ready":
                intent = "unavailable"
            else:
                ok = inspected[4] <= DATA["threshold"]
                intent = "bid" if previous and ok else "empty"
                previous = ok
                version += 1
            if intent == "bid" and order is None:
                order = "open"
                commands.append([i, ["O8", "new", DATA["market"], *DATA["buy"]]])
            elif intent == "empty" and order == "open":
                order = "cancelling"
                commands.append([i, ["C9", "cancel", "O8"]])
        rows.append((intent, version, previous, inspected))
    return list(zip(*rows, strict=True)), commands


def test_required_and_bounded_have_different_orders_even_with_the_same_last_bid():
    for policy, key in [
        (None, "strict"),
        (DATA["max_age_ms"], ""),
        (DATA["smaller_ms"], "smaller"),
    ]:
        (intent, version, previous, windows), commands = evaluate(policy)
        assert list(intent) == WANT[key or "intent"]
        assert list(version) == WANT[f"{key}_version" if key else "version"]
        assert commands == WANT["strict_commands" if key else "commands"]
        if not key:
            assert list(previous) == WANT["previous"]
            assert list(windows) == WANT["outcomes"]


def test_age_applies_to_the_newest_final_close_without_bridging_a_hole():
    limit = DATA["max_age_ms"]
    at = DATA["events"][0][-1]
    assert select([], at, limit) == WANT["none"]
    rows = [row for row in DATA["history"] if row[0] != DATA["gap_end"]]
    assert select(rows, at, limit) == WANT["gap"]
    assert select(DATA["history"], limit, limit)[0] == "ready"
    assert select(DATA["history"], limit + 1, limit)[0] == "expired"
    assert select(DATA["history"], 1000, 1000)[0] == "ready"
    assert select(DATA["history"], 1000, 999)[0] == "expired"
    assert all(type(n) is not int or not 0 <= n < 2**63 for n in DATA["invalid"])
    assert WANT["term"] == [
        "rangeTicks@2",
        ["read", DATA["market"] + ".minute"],
        DATA["count"],
        limit,
    ]


def test_preparation_demands_each_window_at_its_own_anchor():
    setup = DATA["preparation"]
    at = setup["cut"]
    required = at - at % PERIOD
    known = set(setup["history_ends"])
    filled = known | {setup["earlier_end"]}
    newer = known | {setup["newer_end"]}
    age = DATA["max_age_ms"]

    def missing(history, *limits):
        expected = set()
        for limit in limits:
            visible = [
                t for t in history if t <= required and limit is not None and at - t <= limit
            ]
            anchor = max(visible, default=required)
            expected.update(anchor - i * PERIOD for i in range(DATA["count"]))
        return sorted(expected - history)

    assert WANT["preparation"] == dict(
        initial=missing(known, age),
        strict=missing(filled, None),
        expired=missing(filled, DATA["smaller_ms"]),
        mixed=missing(known, None, age),
        filled=missing(filled, age),
        mixed_filled=missing(filled, age, None),
        mixed_newer=missing(newer, age, None),
    )
