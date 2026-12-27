"""Derive summary positions from independent recording contracts without either SDK."""

import json
from pathlib import Path


def read(name):
    return json.loads(Path("contracts/fixtures", name + ".json").read_bytes())


SPEC = read("first_result")
WANT = SPEC["expected"]
CASES = WANT["cases"]
EVENTS = read("event_rules")
TAPE = read("strategy")["input"]
REACT = read("reactions")["expected"]


def test_unavailable_first_attempt_and_history_stop():
    assert set(SPEC["input"]) == set(CASES)
    catalog = read("world_submission")["expected"]
    first, missing = catalog["first"], catalog["gap"]
    assert CASES["day"][:5] == [
        first["rows"],
        first["decisions"],
        first["decisions"],
        first["duplicates"],
        [1, "quote", "X", first["seq"], first["intent"]],
    ]
    assert missing["seq"] == first["seq"] and missing["intent"] == "unavailable"
    for name, row in [("gap", 1), ("history", None)]:
        assert CASES[name][2] == 0
        assert CASES[name][4:7] == [None, [row, "closed.minute", missing["missing_end_ms"]], None]
    assert CASES["history"][:2] == [0, 0]


def test_closed_bar_revision_is_a_decision_without_a_quote():
    bars = TAPE["bar"]["events"]
    final = {(end, rev) for end, rev, closed, _ in bars if closed}
    assert CASES["closed"][:4] == [len(bars), len(final), len(final), 1]
    i = next(i for i, bar in enumerate(bars, 1) if bar[2])
    assert CASES["closed"][4:] == [[i, "bar", "X", None, "target"], None, [i, "quote"], [], True]
    assert WANT["closed"] == dict(
        row=i,
        automatic=False,
        event=dict(type="bar", market="X", at=[bars[i - 1][0]] * 3),
        market="X",
        intent="target",
        target=EVENTS["expected"]["A"]["base"][i - 1],
    )


def test_preparation_recovery_and_later_misalignment():
    pair = EVENTS["expected"]["M"]["base"]
    ready = EVENTS["input"]["review_through"]
    assert pair[0] == pair[-1] == "unavailable"
    assert CASES["start"][5:] == [[1, "alignment", None], None, [1], False]
    market, seq, *_ = TAPE["cross"]["seed"][1]
    for name, n in [("review", ready), ("paired", len(pair))]:
        assert CASES[name][:5] == [
            n,
            n,
            n - pair[:n].count("unavailable"),
            0,
            [2, "quote", market, seq, pair[1]],
        ]
        assert CASES[name][-2] == [1]
    assert CASES["review"][5] is None and CASES["paired"][5] == [len(pair), "alignment", None]
    signal = EVENTS["expected"]["registered"]["base"]
    i = signal.index("empty") + 1
    assert CASES["signal"][4] == [i, "quote", "X", EVENTS["input"]["signal"][i - 1][2], "empty"]
    assert CASES["signal"][5] == [1, "signal", None]


def test_cancel_pending_starts_after_that_strategys_own_command():
    for name, fixture in [("required", "bar_age"), ("observed", "optional_input")]:
        ref = read(fixture)["expected"]
        intents = ref["intent"]
        attempts = [i for i, s in enumerate(intents, 1) if s in {"empty", "bid", "unavailable"}]
        valid = [i for i in attempts if intents[i - 1] != "unavailable"]
        assert CASES[name][:4] == [
            len(intents),
            len(attempts),
            len(valid),
            intents.count("duplicate"),
        ]
        cancel, (_, command, _) = ref["commands"][-1]
        assert command == "cancel"
        assert CASES[name][6] == [min(i for i in valid if i > cancel), "cancel_pending"]
        assert CASES[name][-1] is (valid == attempts)
    assert CASES["required"][5] == [3, "closed.minute", 60000]
    assert CASES["absent"][5:] == [None, None, [], True]


def test_automatic_expiry_and_explicit_expiry_both_count_once():
    rows = REACT["rows"]
    assert CASES["expired"][:4] == [len(rows), rows[-1][1], rows[-1][1], 1]
    assert rows[10][-1][1] == "cancel" and rows[11][0] == "empty" and rows[12][0] == "confirmed"
    assert CASES["expired"][5:7] == [None, [12, "cancel_pending"]]
    auto = REACT["automatic"]
    assert WANT["automatic"] == [7, "timer", auto["at_ms"], rows[6][0]]
    assert CASES["late"][:4] == [8, auto["version"] + 1, auto["version"] + 1, 1]
