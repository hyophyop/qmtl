"""Recorded Binance Spot messages only. No live stream or network fixture."""

from decimal import localcontext
from itertools import permutations
import subprocess
import sys

import pytest

from qmtl_runtime.market_recovery import replay
from qmtl_runtime.transport import Failure, decode, encode
from scripts.dispatch_cases import case

DATA, WANT = case("market_recovery")
TRADES, DEPTH = DATA["trades"], DATA["depth"]
SNAP = DEPTH[3][-1]


def tape(channel, rows, **options):
    return DATA["scope"] | dict(channel=channel, rows=rows) | options


def depth(*messages, capacity=3):
    events = [[1, 1, i, i, raw] for i, raw in enumerate(messages)]
    return replay(tape("depth", events, capacity=capacity))


def delta(start, end, *, b=None, a=None):
    return DEPTH[0][-1] | dict(U=start, u=end, b=b or [], a=a or [])


def outcomes(result):
    return [x["outcome"] for x in result["history"]]


def test_trade_identity_is_scoped_and_independent_of_first_arrival_and_print_time():
    want = WANT["trades"]
    result = replay(tape("trade", TRADES))
    assert outcomes(result) == want["outcomes"]
    assert [x["id"] for x in result["accepted"]] == want["ids"]
    assert result["accepted"][0]["source"] == want["first"]
    assert {r["trade_ms"] for r in result["accepted"]} == {1}
    assert {r["price"] for r in result["accepted"]} == {"100"}
    assert result["conflict_at"] == want["conflict_at"]
    assert not result["usable"] and not result["every_event"] and not result["trade"]
    good = replay(tape("trade", TRADES[:5]))
    assert good["usable"] and good["accepted"] == result["accepted"]
    assert replay(tape("trade", TRADES[5:], session="new"))["accepted"][0]["buyer_maker"]


def test_gap_requires_a_bridge_or_a_new_base_and_preserves_receipt_order():
    want = WANT["depth"]
    result = replay(tape("depth", DEPTH))
    assert outcomes(result) == want["outcomes"]
    assert [x["position"] for x in result["history"]] == want["position"]
    assert [x["range"] for x in result["accepted"]] == want["updates"]
    assert [x["source"][-1] for x in result["accepted"]] == want["original_positions"]
    assert [x["applied_at"] for x in result["accepted"]] == [4, 7, 7, 9]
    assert [x["gap"] for x in result["history"] if x["gap"]] == want["gaps"]
    assert result["conflict_at"] == want["conflict_at"]
    assert result["book"] is None and not result["usable"]
    for end, pos in [(4, 44), (7, 48), (9, 53)]:
        observed = replay(tape("depth", DEPTH[:end]))
        assert observed["usable"] and observed["book"] == want[f"after_{pos}"]
        assert observed["accepted"] == [x for x in result["accepted"] if x["applied_at"] <= end]
    for end in [1, 2, 3, 6, 8, 10]:
        assert replay(tape("depth", DEPTH[:end]))["book"] is None


def test_all_permutations_of_price_changes_do_not_add_quantities_or_publish_a_hole():
    moves = [
        delta(43, 44, b=[["98", "0"], ["99", "6"]]),
        delta(45, 45, a=[["101", "0"], ["102", "9"]]),
        delta(46, 47, b=[["99", "2"]]),
        delta(48, 48, a=[["102", "7"], ["103", "0"]]),
        delta(49, 50, a=[["103", "5"]]),
    ]
    for ordering in permutations(moves):
        result = depth(SNAP, *ordering, capacity=4)
        assert result["book"] == {"bids": [["99", "2"]], "asks": [["102", "7"], ["103", "5"]]}
        assert [step["range"] for step in result["accepted"]] == [[x["U"], x["u"]] for x in moves]
        assert [x["source"][-1] for x in result["accepted"]] == [2 + ordering.index(x) for x in moves]
        assert result["usable"] and not result["every_event"]


def test_earliest_buffered_range_covering_next_position_owns_the_update():
    later = delta(46, 48, b=[["99", "1"]])
    other = delta(45, 49, b=[["99", "2"]])
    bridge = delta(43, 45)
    expected = [[43, 45], [46, 48], [45, 49]]
    first = depth(SNAP, later, other, bridge)
    assert [c["range"] for c in first["accepted"]] == expected
    second = depth(SNAP, other, later, bridge)
    assert [c["range"] for c in second["accepted"]] == [expected[0], expected[-1]]
    assert first["book"] == second["book"]


def test_repeated_overflow_retains_the_highest_unrecovered_position():
    sample, expected = DATA["overflow"], WANT["overflow"]
    changes = [delta(*span) for span in sample["ranges"]]
    snapshots = [SNAP | {"lastUpdateId": n} for n in sample["snapshots"]]
    # Keep the next position missing in both permutations.
    for base, ranges in ((SNAP, changes), (SNAP | {"lastUpdateId": 40}, changes[2:] + changes[:2])):
        result = depth(base, *ranges, *snapshots, capacity=sample["capacity"])
        assert outcomes(result).count("overflow") == 2
        second = result["history"][len(ranges)]
        assert second["outcome"] == "overflow" and second["floor"] == expected["floor"]
        assert outcomes(result)[-len(snapshots):] == expected["outcomes"]
        assert not result["accepted"] and result["usable"]
        assert result["history"][-1]["position"] == expected["floor"]
        held = depth(base, *ranges, *snapshots[:-1], capacity=sample["capacity"])
        assert not held["usable"] and held["book"] is None


def test_competing_ranges_never_lower_the_required_snapshot():
    moves = [delta(a, b) for a, b in [(43, 44), (45, 47), (47, 48), (49, 51), (46, 49), (52, 53)]]
    for size in (1, 2, len(moves)):
        for sequence in permutations(moves):
            high = 0
            for step in depth(SNAP, *sequence, capacity=size)["history"]:
                assert step["floor"] >= high
                high = step["floor"]


def test_overflow_and_crossed_book_cannot_resume_from_an_older_snapshot():
    for changes, why, floor in [
        ([delta(50, 52), delta(48, 49)], "overflow", 52),
        ([delta(42, 44, b=[["101", "4"]])], "crossed", 44),
    ]:
        before = depth(SNAP, *changes, capacity=1)
        assert outcomes(before)[-1] == why and not before["usable"]
        assert before["book"] is None and before["history"][-1]["floor"] == floor
        stale = SNAP | dict(lastUpdateId=floor - 1)
        replacement = SNAP | dict(lastUpdateId=floor)
        recovered = depth(SNAP, *changes, stale, replacement, capacity=1)
        assert outcomes(recovered)[-2:] == ["snapshot_too_old", "applied"]
        assert recovered["book"] == {k: SNAP[k] for k in ("bids", "asks")}
        assert recovered["accepted"] == []


@pytest.mark.parametrize("field,value", [
    ("U", True), ("u", -1), ("u", 41), ("s", "WRONG"), ("E", None),
    ("e", "aggTrade"), ("extra", 1), ("a", [["0", "1"]]), ("b", [1]),
    ("a", [["1", "-1"]]), ("b", [["1", "1.1"], ["1.0000", "2"]]),
    ("b", [["100", "1e0"]]), ("a", [["102", 0]]), ("b", [["9" * 33, "1"]]),
])
def test_invalid_copy_does_not_claim_range_or_replace_a_good_book(field, value):
    valid = DEPTH[0][-1]
    result = depth(SNAP, valid | {field: value}, valid)
    assert outcomes(result) == ["applied", "invalid", "applied"]
    assert result["book"] == WANT["depth"]["after_44"]


def test_canonical_prices_preserve_every_digit_and_do_not_depend_on_ambient_precision():
    exact = "99.11234567891123456789112345678911"
    with localcontext() as ctx:
        ctx.prec = 3
        first = delta(43, 43, b=[[exact, "2.00"]])
        result = depth(SNAP, first, first | dict(b=[[exact, "2"]]))
        assert result["book"]["bids"][0] == [exact, "2"]
        assert outcomes(result)[-1] == "duplicate"
        assert depth(SNAP, first, first | dict(b=[[exact[:-1] + "2", "2"]]))["conflict_at"] == 2


@pytest.mark.parametrize("field,value", [
    ("e", "aggTrade"), ("s", "OTHER"), ("E", False), ("t", False), ("T", "10"),
    ("p", "-1"), ("q", "0.0"), ("m", 0), ("M", 1), ("fake", {}),
])
def test_trade_validation_and_retired_generation(field, value):
    good = TRADES[1][-1]
    events = [
        [1, 3, 90, 90, good | {field: value}],
        [1, 2, 89, 90, good],
        [1, 1, 88, 90, good | {"m": True}],
    ]
    result = replay(tape("trade", events))
    assert outcomes(result) == ["invalid", "accepted", "retired"]
    assert result["conflict_at"] is None


def test_reject_unproved_continuity_invalid_envelopes_and_future_observations():
    for channel in WANT["unsupported"]:
        with pytest.raises(Failure, match="unsupported_channel"):
            replay(tape(channel, []))
    for invalid in [
        tape("trade", [], capacity=0), tape("trade", TRADES, session=""),
        tape("trade", TRADES, symbol="bad"), tape("trade", TRADES, socket="real"),
        tape("trade", TRADES[::-1]), tape("trade", [[1, 1, 91, 90, TRADES[0][-1]]]),
        tape("depth", [[False, 1, 1, 1, SNAP]]), tape("trade", [None]),
    ]:
        with pytest.raises(Failure, match="invalid_input"):
            replay(invalid)
    for many in (tape("trade", TRADES * 600), tape("depth", [], capacity=1025)):
        with pytest.raises(Failure, match="message_limit"):
            replay(many)


def test_empty_or_invalid_only_print_stream_cannot_support_a_decision():
    for rows in ([], TRADES[:1]):
        result = replay(tape("trade", rows))
        assert not result["usable"] and not result["accepted"]


def test_reverse_order_drain_keeps_all_original_receipts():
    updates = [delta(n, n) for n in range(1066, 42, -1)]
    result = depth(SNAP, *updates, capacity=1024)
    assert result["usable"]
    assert [x["range"] for x in result["accepted"]] == [[n, n] for n in range(43, 1067)]
    assert [x["source"][-1] for x in result["accepted"]] == list(range(1025, 1, -1))
    assert {x["applied_at"] for x in result["accepted"]} == {1025}


def test_single_json_input_replays_without_a_service():
    args = [sys.executable, "-m", "qmtl_runtime.market_recovery"]
    request = tape("depth", DEPTH[:7])
    process = subprocess.run(args, input=encode(request), capture_output=True, check=True, timeout=20)
    assert decode(process.stdout) == replay(request)
    malformed = subprocess.run(args, input=b'{"rows":[],"rows":[]}', capture_output=True, timeout=20)
    assert malformed.returncode == 1 and decode(malformed.stdout)["error"] == "invalid_input"
