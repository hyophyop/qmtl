"""No cross-channel promotion, inferred continuity or early authority."""

import json
from dataclasses import replace
from decimal import Decimal

import pytest
from qmtl_runtime.channel_codec import Channel, Market
from qmtl_runtime.channel_compare import (
    DecodeCosts,
    SourceBytes,
    predict_pairs,
    spot_pairs,
)
from qmtl_runtime.channel_replay import (
    Access,
    Arrival,
    Feed,
    Interruption,
    MarketStatus,
    Pulse,
    Status,
    Trading,
    decisions,
    first_different,
    replay,
)
from qmtl_runtime.market_stream import Reason
from qmtl_runtime.transport import Failure

from scripts.channel_study import FIXTURE, message

DATA = json.loads(FIXTURE.read_text(), parse_float=Decimal)["input"]
SPOT = Feed(Channel.JSON, "BTCUSDT", "S", 2, 50)
TOP = Feed(Channel.TOP, Market(931, 2), "P", 5, 50)
FULL = replace(TOP, channel=Channel.FULL)
STATUS = Status(TOP.market, "P", 5, MarketStatus.REGISTERED, Trading.OPEN, 0, 500)
GRANT = Access(TOP, True, True, STATUS)
Q = Decimal("40")


def arrival(feed, k, t, **changes):
    if feed.channel.spot:
        if feed.channel is Channel.JSON:
            raw = message(DATA["binance"]["json"][str(k)]).encode()
        else:
            raw = bytes.fromhex(DATA["binance"]["sbe_hex"][str(k)])
    else:
        raw = message(DATA["predict"][feed.channel.value][k]).encode()
    return replace(Arrival(raw, feed.session, feed.generation, t, t + 1), **changes)


def test_duplicate_and_retired_copy_never_renew_the_current_quote():
    a = arrival(SPOT, 41, 4)
    late = arrival(SPOT, 47, 60, generation=1, raw=b"bad")
    repeated = arrival(SPOT, 41, 52)
    live = replay(SPOT, (a, repeated, late))
    assert [item.reason for item in live.skipped] == [Reason.DUPLICATE.value, Reason.RETIRED.value]
    assert len(live.selected) == 1 and live.selected[0].expires_us == 54
    allowed = Access(SPOT, True, True)
    assert live.recovery(allowed, 54) == "not_current"
    other = replace(SPOT, channel=Channel.SBE)
    fresh = replay(other, (arrival(other, 47, 51),))
    assert fresh.recovery(replace(allowed, feed=other), 54) is None
    assert fresh.recovery(allowed, 54) == "different_feed"
    assert live.recovery(allowed, 54) == "not_current"


def test_receipt_ties_keep_owner_order_and_source_time_is_not_the_local_clock():
    sbe = replace(SPOT, channel=Channel.SBE, generation=17)
    a = replay(
        SPOT,
        (arrival(SPOT, 42, 100), arrival(SPOT, 41, 100), arrival(SPOT, 47, 98, checked_us=103)),
    )
    b = replay(sbe, (arrival(sbe, 47, 98),))
    assert [x.position for x in a.selected] == [1, 3]
    assert a.skipped[0].reason == Reason.OLD.value
    assert b.selected[0].source_us == 1700000000000047
    assert b.selected[0].expires_us == 148
    assert spot_pairs(a, b)["tied"] == [47]
    with pytest.raises(Failure, match="wrong_scope"):
        spot_pairs(a, replay(replace(sbe, session="X"), ()))
    with pytest.raises(Failure, match="noncausal_input"):
        replay(SPOT, (arrival(SPOT, 41, 2), arrival(SPOT, 42, 1)))


def test_same_channel_historical_conflict_seals_only_that_trail():
    row = arrival(SPOT, 41, 5)
    conflict = arrival(SPOT, 41, 7, raw=row.raw.replace(b"1.500", b"1.501"))
    trail = replay(SPOT, (row, arrival(SPOT, 42, 6), conflict, arrival(SPOT, 47, 8)))
    assert [o.book.update for o in trail.selected] == [41, 42]
    assert trail.recovery(Access(SPOT, True, True), 10) == Reason.CONFLICT.value
    assert trail.skipped[-1].reason == Reason.CONFLICT.value
    assert replay(SPOT, (row,)).recovery(Access(SPOT, True, True), 6) is None


@pytest.mark.parametrize(
    "reason", [Reason.GAP, Reason.POLICY, Reason.LOST, Reason.RESTART, Reason.OVERFLOW]
)
def test_recovery_requires_a_new_baseline_with_valid_access(reason):
    trail = replay(TOP, (arrival(TOP, 0, 1), Interruption(reason, 10), arrival(TOP, 1, 11)))
    assert len(trail.selected) == 1 and trail.recovery(GRANT, 12) == reason.value
    renewed = replace(TOP, generation=6)
    active = replace(GRANT, feed=renewed)
    old = arrival(TOP, 1, 15)
    fresh = arrival(renewed, 1, 22)
    rebuilt = replay(renewed, (old, fresh))
    assert len(rebuilt.selected) == 1
    assert rebuilt.recovery(GRANT, 23) == "different_feed"
    assert rebuilt.recovery(active, 23) == "status_unavailable"
    active = replace(active, status=replace(STATUS, generation=6))
    assert rebuilt.recovery(active, 23) is None
    assert rebuilt.recovery(replace(active, granted=False), 23) == "permission_changed"
    assert rebuilt.recovery(active, 72) == "not_current"


@pytest.mark.parametrize("market", list(MarketStatus))
@pytest.mark.parametrize("trading", list(Trading))
def test_immediate_matching_rechecks_both_statuses(market, trading):
    status = replace(STATUS, state=market, trading=trading)
    trail = replay(TOP, (arrival(TOP, 1, 2),))
    access = replace(GRANT, status=status)
    open_market = market.value in {"REGISTERED", "PRICE_PROPOSED", "PRICE_DISPUTED", "UNPAUSED"}
    if open_market and trading is Trading.OPEN:
        assert decisions(trail, access, Q)[0].command is Pulse.NEW
    else:
        with pytest.raises(Failure):
            decisions(trail, access, Q)


@pytest.mark.parametrize(
    "updates,why",
    [
        (dict(subscribed=False), "not_subscribed"),
        (dict(granted=False), "permission_changed"),
        (dict(depth=True), "missing_depth"),
        (dict(every_event=True), "unproven_continuity"),
        (dict(status=None), "status_unavailable"),
        (dict(status=replace(STATUS, session="P2")), "status_unavailable"),
        (dict(status=replace(STATUS, market=Market(91, 2))), "status_unavailable"),
        (dict(status=replace(STATUS, until_us=3)), "status_unavailable"),
        (dict(status=replace(STATUS, from_us=4)), "status_unavailable"),
    ],
)
def test_permission_observation_and_market_status_have_independent_lifetimes(updates, why):
    trail = replay(TOP, (arrival(TOP, 1, 2),))
    access = replace(GRANT, **updates)
    assert trail.recovery(access, 3) == why
    with pytest.raises(Failure, match=why):
        decisions(trail, access, Q)


def test_same_projection_does_not_restore_depth_or_create_shared_events():
    top = replay(TOP, (arrival(TOP, 0, 1), arrival(TOP, 0, 14)))
    full = replay(FULL, (arrival(FULL, 0, 1), arrival(FULL, 1, 2)))
    assert top.selected[0].expires_us == 51 and len(top.selected) == 1
    assert len(full.selected) == 2 and full.selected[0].top == full.selected[1].top
    pairs = predict_pairs(top, full)
    assert pairs["same_top_projection"] == [True, False] and pairs["same_source_events"] == 0
    assert not any(pairs["same_depth"])
    access = replace(GRANT, feed=FULL, depth=True)
    assert full.recovery(access, 50) is None
    assert first_different(decisions(top, GRANT, Q), decisions(full, access, Q)) == dict(
        observation=2, signal=2, command=2
    )
    with pytest.raises(Failure, match="wrong_scope"):
        decisions(full, GRANT, Q)


def test_source_timestamp_does_not_manufacture_a_tick_or_reverse_the_book():
    first = arrival(FULL, 0, 1)
    duplicate = arrival(FULL, 0, 3)
    newer = arrival(FULL, 1, 8)
    older = arrival(FULL, 0, 11)
    trail = replay(FULL, (first, duplicate, newer, older))
    assert [x.position for x in trail.selected] == [1, 3]
    assert [s.reason for s in trail.skipped] == [Reason.DUPLICATE.value, Reason.OLD.value]
    assert trail.selected[-1].expires_us == 58


def test_empty_side_and_crossed_snapshot_do_not_grant_liquidity():
    high = arrival(TOP, 1, 3)
    empty = arrival(TOP, 1, 4, raw=high.raw.replace(b"[0.41,50]", b"null"))
    crossed = arrival(TOP, 1, 5, raw=high.raw.replace(b"0.41", b"0.43"))
    trail = replay(TOP, (high, empty))
    assert [s.command for s in decisions(trail, GRANT, Q)] == [Pulse.NEW, Pulse.CANCEL]
    assert replay(TOP, (crossed,)).recovery(GRANT, 6) == "crossed_snapshot"


def test_changes_before_activation_or_at_expiry_cannot_select_a_book():
    trail = replay(TOP, (arrival(TOP, 1, 7, checked_us=57),))
    assert trail.held == "expired_before_use" and not trail.selected
    trail = replay(TOP, (arrival(TOP, 1, 7, session="old"), arrival(TOP, 1, 9)))
    assert trail.held == Reason.SESSION.value and not trail.selected
    for flag in ("subscribed", "granted", "depth", "every_event"):
        with pytest.raises(Failure):
            replace(GRANT, **{flag: 1})


def test_cost_input_binding_includes_channel_order_and_message_boundaries():
    frames = (arrival(TOP, 0, 1), arrival(TOP, 1, 2))
    source = SourceBytes.identify(TOP, frames)
    baseline = DecodeCosts(source, 11, 8, 12, 140)
    measured = DecodeCosts(source, 12, 6, 0, 0)
    assert measured.delta(baseline) == dict(
        parse_ns=1, normalize_ns=-2, copy_ns=-12, copied_bytes=-140
    )
    a, b = frames
    moved = (replace(a, raw=a.raw + b.raw[:1]), replace(b, raw=b.raw[1:]))
    for other in (frames[::-1], moved):
        with pytest.raises(Failure, match="wrong_scope"):
            replace(measured, source=SourceBytes.identify(TOP, other)).delta(baseline)
    with pytest.raises(Failure):
        replace(measured, parse_ns=-1)


def test_newer_duplicate_does_not_extend_expiry_or_permit_rollback():
    first = arrival(FULL, 0, 1)
    equal = arrival(FULL, 0, 3, raw=first.raw.replace(b"000001", b"000009"))
    late = arrival(FULL, 1, 8)
    trail = replay(FULL, (first, equal, late))
    assert [s.reason for s in trail.skipped] == [Reason.DUPLICATE.value, Reason.OLD.value]
    assert len(trail.selected) == 1 and trail.selected[0].expires_us == 51


def test_costs_do_not_cross_generation_masks_even_with_equal_bytes():
    row = arrival(TOP, 0, 1)
    assert SourceBytes.identify(TOP, (row,)) != SourceBytes.identify(
        TOP, (replace(row, generation=1),)
    )
