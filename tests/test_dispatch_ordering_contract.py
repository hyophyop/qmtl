"""Check the hand-worked dispatch examples without a runtime, journal, or transport."""

import json
from pathlib import Path


EXAMPLE = json.loads(Path("contracts/fixtures/dispatch_ordering.json").read_text())
DATA = EXAMPLE["input"]
WANT = EXAMPLE["expected"]


def test_original_expiry_and_maximum_seen_position_bound_each_success():
    assert DATA["cases"].keys() == WANT["cases"].keys()
    start = DATA["initial"]
    for name, (inputs, check_at, source) in DATA["cases"].items():
        last, result, count = WANT["cases"][name]
        times = [DATA["reserve_us"], *(event[1] for event in inputs), check_at]
        assert times == sorted(times)
        samples = [start, *(row[2:] for row in inputs if row[0] != "gap")]
        session, n = source
        values = [(number, end) for key, number, end in samples if key == session]
        assert count == int(result == "consumed")
        if count:
            assert n == max(number for number, _ in values)
            (expiry,) = {end for number, end in values if number == n}
            assert check_at < expiry
            sessions = [start[0], *(row[2] for row in inputs if row[0] == "resync")]
            assert session == list(dict.fromkeys(sessions))[-1]
        if last == "quote_conflict":
            assert len({end for number, end in values if number == n}) > 1
            assert result == "gap"
        if last == "retired_session":
            assert inputs[-1][2] == start[0] != inputs[0][2]
        if name in ("gap_high", "pending", "rollback", "gap_rollback"):
            assert n < max(number for number, _ in values) and count == 0
    for name in ("boundary", "full_expired"):
        inputs, at, _ = DATA["cases"][name]
        assert at == (inputs[-1][-1] if inputs else start[-1])
        assert WANT["cases"][name][1:] == ["stale_quote", 0]


def test_distinct_effective_fills_and_terminal_releases_conserve_the_limit():
    assert DATA["notices"].keys() == WANT["notices"].keys()
    for name, events in DATA["notices"].items():
        assert events[-1][0] < DATA["notice_expiry_us"]
        results, triggers, used, reserved, available, sends = WANT["notices"][name]
        pairs = list(zip(events, results, strict=True))
        fills = {row[2]: row[3] for row, status in pairs if status == "fill"}
        assert triggers == list(fills) and len(triggers) == results.count("fill")
        assert used == sum(fills.values())
        closed = any(
            status == "stored" and (
                row[1] == "cancel_final" or row[1:3] == ["deny", DATA["order"]]
            )
            for row, status in pairs
        )
        assert reserved == (0 if closed else DATA["lots"] - used)
        assert available + used + reserved == DATA["limit"]
        assert sends == results.count("consumed")
        for row, status in pairs:
            if status == "consumed":
                assert row[1] in ("cancel", "amend")
            if row[1] == "trade" and status == "unchanged":
                assert fills[row[2]] == row[3]
            if row[1] == "trade" and status == "conflict":
                assert fills[row[2]] != row[3]


def test_arrival_order_and_activation_boundaries():
    control = json.loads(Path("contracts/fixtures/dispatch_recovery.json").read_text())
    delay = control["input"]["rule"]["delay_us"]
    for name in ("accept_first", "amend"):
        received, *rest = DATA["notices"][name]
        active = received[0] + delay
        assert received[2] is False
        statuses = WANT["notices"][name][0][1:]
        for row, status in zip(rest, statuses, strict=True):
            if row[1] in ("trade", "amend"):
                assert (row[0] < active) == (status == "not_active")
    fill, late, *rest = DATA["notices"]["fill_first"]
    assert fill[0] < late[0] < rest[-1][0] < late[0] + delay
    assert WANT["notices"]["fill_first"][1] == [fill[2], rest[-1][2]]
