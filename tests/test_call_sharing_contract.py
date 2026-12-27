"""Independent event, operand and reservation arithmetic for shared calls."""

import json
from pathlib import Path

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "call_sharing.json").read_text())
QUOTES = json.loads((ROOT / "strategy_authoring.json").read_text())["input"]["quotes"]
DATA, WANT = CASE["input"], CASE["expected"]


def test_only_new_quotes_generate_demands_and_state_changes():
    _, previous = DATA["slot"]
    version, seen = 0, set()
    current = None
    commands = []
    for i, (seq, _, bid, ask) in enumerate(QUOTES):
        assert WANT["before"][i] == version
        if seq in seen:
            intent = "duplicate"
            x = result = None
        else:
            seen.add(seq)
            x = (ask - bid) + 1
            result = x // DATA["operation"][-1]
            eligible = result >= DATA["minimum"]
            intent = "bid" if previous and eligible else "empty"
            previous = eligible
            version += 1
            if intent == "bid" and current is None:
                commands.append([i + 1, ["O8", "new", "X", bid, DATA["size"]]])
                current = "working"
            elif intent == "empty" and current == "working":
                commands.append([i + 1, ["C9", "cancel", "O8"]])
                current = "pending_cancel"
        assert WANT["input"][i] == x and WANT["result"][i] == result
        assert WANT["version"][i] == version and WANT["intent"][i] == intent
        assert WANT["previous"][i] is previous
    assert current == "pending_cancel" and WANT["commands"] == commands


def test_equal_arguments_can_have_distinct_origins():
    name, version, shape, divisor = DATA["operation"]
    assert DATA["argument"] != DATA["alternative"]
    assert DATA["other_version"] != version and name == "desk.half_edge" and shape == "floor_div"
    for i, (_, _, bid, ask) in enumerate(QUOTES):
        assert (ask - bid) + 1 == ask - (bid - 1)
        x = WANT["input"][i]
        fresh = int(x is not None)
        for group in ("separate", "different_tree", "different_version"):
            assert WANT[group][i] == 2 * fresh
        assert WANT["shared"][i] == fresh
        assert WANT["nested"][i] == ([] if x is None else [x, x // divisor])
        assert WANT["skipped"][i] == WANT["missing"][i] == 0
    assert sum(WANT["shared"]) == len({row[0] for row in QUOTES})
    assert DATA["sharing"] not in DATA["invalid"]
