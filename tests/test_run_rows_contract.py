"""Derive the affected outputs from the public tapes and the independent ledgers."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"
CASE = json.loads((ROOT / "run_rows.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def source(name):
    case = json.loads((ROOT / DATA["sources"][name]).read_bytes())
    return case["input"], case["expected"]


def test_bid_after_a_duplicate_and_a_later_quote_on_the_other_market():
    tape, want = source("amount")
    states = want["states"]
    assert len(states) == WANT["counts"]["amount"]
    assert [row[0] for row in states] == WANT["versions"]["amount"]
    assert states[2] == states[3]
    at, command = next((i, c) for i, c in want["commands"] if i > 3 and c[1] == "new")
    assert WANT["bid"]["amount"] == [at, "X", tape["quotes"][-1][0], *command[2:], command[0]]
    assert command[-1] == states[at - 2][2]

    tape, want = source("pair")
    assert len(tape["events"]) == len(want["intents"]) == WANT["counts"]["pair"]
    at = max(i for i, intent in enumerate(want["intents"], 1) if intent == "bid")
    event, command = tape["events"][at - 1], want["orders"][-1]
    assert event[0] != command[2] and WANT["versions"]["pair"] is None
    assert WANT["bid"]["pair"] == [at, *event[:2], *command[2:], command[0]]


def test_inclusive_age_limit_does_not_imply_a_new_command_for_each_bid():
    tape, want = source("window")
    window = DATA["window"]
    assert window["max_age_ms"] == tape["max_age_ms"]
    assert window["closed_bars"] == 512
    first, step = window["first_ms"], window["step_ms"]
    n = (window["max_age_ms"] - first) // step + 1
    assert first + (n - 1) * step == window["max_age_ms"]
    assert n + 1 == window["quotes"] == WANT["counts"]["window"]
    assert WANT["versions"]["window"] == {"1": 1, str(n): n, str(n + 1): n}
    assert want["commands"][0][1][3:] == tape["buy"]
    assert WANT["bid"]["window"] == [
        n, tape["market"], window["first_seq"] + n - 1, tape["market"], *tape["buy"], None,
    ]


def test_each_edit_targets_a_real_row_outside_the_command_journal():
    assert DATA["actions"] == ["evaluate", "simulate"]
    assert len(DATA["edits"]) == 30
    for name, numbers in WANT["bad_rows"].items():
        changes = [(n, key) for case, n, key, _ in DATA["edits"].values() if name == case]
        repeated = {change for change in changes if changes.count(change) > 1}
        assert repeated == ({(10, "private.version")} if name == "amount" else set())
        assert sorted({n for n, _ in changes}) == numbers
        assert all(1 < n <= WANT["counts"][name] and key != "command" for n, key in changes)
    assert WANT["effects"] == {"submissions": 0, "resumes": 0, "withdrawals": 0}
    assert WANT["recovery"] == "same_run" and WANT["invalid"] == "invalid_response"
