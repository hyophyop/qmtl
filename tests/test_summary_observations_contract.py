"""Derive observations from the original fixture clocks and decision ledgers."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"


def read(name):
    example = json.loads((ROOT / f"{name}.json").read_bytes())
    return example["input"], example["expected"]


DATA, WANT = read("summary_observations")
SOURCES, FIRST = read("first_result")
STRATEGY, _ = read("strategy")


def test_first_attempt_can_precede_the_first_valid_action():
    market, ledger = read("market_review")
    events, intents = market["events"], ledger["intents"]
    at, received, applied = DATA["last_stamp"]["pair"]
    assert events[-1][2] == at < received < applied
    assert intents[:2] == ["unavailable", "bid"]
    start = events[0][2]
    assert WANT["cases"]["pair"] == [
        len(events), 1, events[0][1], intents[0], None, [start, received], 2,
    ]
    assert WANT["prefixes"]["not_yet_valid"] == [
        1, 1, events[0][1], intents[0], None, [start, start], None,
    ]
    assert WANT["prefixes"]["empty"] == [0, None, None, None, None, None, None]

    cross = STRATEGY["cross"]
    events = cross["seed"] + cross["updates"] + [cross["late"]]
    _, rules = read(SOURCES["paired"][0])
    first_valid = FIRST["cases"]["paired"][4]
    assert first_valid[:4] == [2, "quote", *events[1][:2]]
    assert WANT["cases"]["paired"] == [
        len(events), 1, events[0][1], rules["M"]["base"][0], None,
        [events[0][2], events[-1][2]], first_valid[0],
    ]


def test_unconfirmed_close_and_quote_with_observed_window():
    bars = STRATEGY["bar"]["events"]
    first = next(i for i, (_, _, final, _) in enumerate(bars, 1) if final)
    assert first == FIRST["closed"]["row"] == 2
    assert WANT["prefixes"]["skipped"] == [1, None, None, None, None, [0, 0], None]
    assert WANT["cases"]["closed"] == [
        len(bars), first, None, FIRST["closed"]["intent"], None,
        [bars[0][0], bars[-1][0]], first,
    ]
    source, _ = read("run_rows")
    window = source["window"]
    high, low, _ = window["hlc"]
    n, start = window["quotes"], window["first_ms"]
    assert WANT["cases"]["window"] == [
        n, 1, window["first_seq"], "empty", high - low,
        [start, start + (n - 1) * window["step_ms"]], 1,
    ]


def test_manual_timer_counts_and_automatic_expiry_does_not_extend_the_span():
    name, late = SOURCES["late"]
    source, ledger = read(name)
    events = source["events"]
    first = [1, events[0][2], ledger["rows"][0][0], None]
    assert events[4][0] == "timer" and FIRST["automatic"][:3] == [7, "timer", events[6][1]]
    assert WANT["prefixes"]["manual_timer"] == [5, *first, [events[0][1], events[4][1]], 1]
    assert WANT["prefixes"]["automatic_timer"] == [7, *first, [events[0][1], events[5][1]], 1]
    assert WANT["cases"]["late"] == [8, *first, [events[0][1], source[late]], 1]


def test_edits_cover_both_projections_and_leave_the_accepted_run_available():
    assert DATA["actions"] == ["evaluate", "simulate"]
    assert DATA["placement"] == WANT["requested"] == "auto" and WANT["placement"] == "local"
    assert {k for k, *_ in DATA["edits"].values()} == DATA["recordings"].keys()
    assert DATA["prefix_edits"].keys() == WANT["prefixes"].keys()
    for label, (_, stop, key, change) in DATA["prefix_edits"].items():
        expected = WANT["prefixes"][label]
        assert expected[0] == stop
        assert json.dumps(expected[WANT["columns"].index(key)]) != json.dumps(change)
    assert WANT["invalid"] == "invalid_response" and WANT["recovery"] == "same_run"
    assert WANT["effects"] == {"resumes": 0, "submissions": 0, "trades": 0}
