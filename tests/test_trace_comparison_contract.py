"""Cross-check first differences from earlier recorded input contracts, without an SDK."""

import json
from pathlib import Path


def case(name):
    return json.loads((Path("contracts/fixtures") / name).read_bytes())


CONTRACT = case("trace_comparison.json")
DATA, WANT = CONTRACT["input"], CONTRACT["expected"]
DAY, EDIT, FILL, BARS = map(case, DATA["fixtures"])


def first(left, right):
    return next((i for i, (a, b) in enumerate(zip(left, right, strict=True), 1) if a != b), None)


def commands(rows):
    return [dict(rows).get(i) for i in range(1, 16)]


def test_window_and_effects_are_distinct():
    example = DAY["expected"]
    window = WANT["window"]
    assert DATA["cases"].keys() == WANT["cases"].keys()
    assert WANT["cases"]["window"] == [
        "complete",
        len(example["short"]),
        first(example["base"], example["short"]),
        None,
        1,
        None,
    ]
    seq, _, bid, _ = DAY["input"]["quotes"][0]
    assert seq == window["seq"] and window["command"] == [None, ["O8", "new", "X", bid, 1]]
    assert [window[k]["intent"] for k in ("left", "right")] == [
        example["base"][0],
        example["short"][0],
    ]
    assert WANT["cases"]["source"] == ["different_input", 0, None, None, None, None]
    assert WANT["modes"] == ["hypothetical", "simulated"]
    assert WANT["cases"]["modes"] == WANT["cases"]["equivalent"]
    assert not any(WANT["effects"].values())


def test_private_write_can_change_before_or_without_a_decision_change():
    states = EDIT["expected"]
    for label in ("state_only", "state_guard", "both"):
        _, left, right = DATA["cases"][label]
        first_decision = states["first_change"][right]
        first_private = 1
        if right == "replace_only":
            # The narrow quote changes what the next observation can read.
            first_private = next(
                i
                for i, event in enumerate(BARS["input"]["events"], 1)
                if event[0] == "quote" and event[1] in EDIT["input"]["narrow"]
            )
        changed = states["commands"] if right == "edited" else states["original_commands"]
        first_command = first(commands(states["original_commands"]), commands(changed))
        assert WANT["cases"][label] == [
            "complete",
            len(states[left]),
            first_decision,
            first_private,
            first_command,
            None,
        ]
    _, _, *positions = WANT["cases"]["both"]
    for n, result in zip(DATA["prefixes"], WANT["prefixes"], strict=True):
        assert result == ["prefix", n, *(p if p and p <= n else None for p in positions)]


def test_timer_alignment_and_bar_holds():
    expected = BARS["expected"]
    assert WANT["cases"]["hold"] == [
        "complete",
        len(expected["intent"]),
        first(expected["strict"], expected["intent"]),
        first(expected["strict_version"], expected["version"]),
        first(commands(expected["strict_commands"]), commands(expected["commands"])),
        None,
    ]
    tape = FILL["input"]
    quote_time = tape["events"][1][1]
    expiry = quote_time + tape["declaration"]["decision"]["ttl_ms"]
    following = tape["late_next_quote_ms"]
    assert expiry < following < quote_time + DATA["late_ttl_ms"]
    assert WANT["clock"] == [[True, "timer", expiry], [False, "quote", following]]
    assert WANT["cases"]["clock"] == ["misaligned", 6, None, None, None, 7]
