"""Paired full recomputation and cached execution against independent examples."""

from copy import deepcopy
import pytest

from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from scripts.strategy_cases import (
    DATA,
    REPLAY,
    DEFINITIONS,
    EXPECTED,
    alarm,
    assert_replay,
    bar,
    bar_case,
    cross_case,
    check_standing,
    standing_case,
    fill,
    main_case,
    quote,
    quotes,
    recording,
    registered,
    signal_case,
    stamp,
)


@pytest.fixture
def replay(kernel_path):
    with Kernel(kernel_path) as kernel:

        def run(which, inputs):
            ir = DEFINITIONS[which] if isinstance(which, str) else which

            def compute(kind):
                return kernel("strategyReplay", strategy=ir, recording=inputs, evaluation=kind)

            result = compute("incremental")
            assert result == compute("reference")
            return result

        yield run


def test_inventory_and_first_difference(replay):
    inputs = main_case()
    actual = replay("B1", inputs)
    rows = assert_replay(actual, EXPECTED["minimum_5"])
    ir = deepcopy(DEFINITIONS["B1"])
    ir["decision"]["minimum"] = REPLAY["changed_minimum"]
    fewer = assert_replay(replay(ir, inputs), EXPECTED["minimum_6"])
    assert (
        next(x["event"]["seq"] for x, y in zip(rows, fewer) if x["intent"] != y["intent"])
        == EXPECTED["minimum_6"]["first_difference"]
    )
    assert all(x["event"]["type"] != "fill" for x in fewer)
    ordinary = replay("B", recording(inputs["events"][:-1]))
    assert ordinary["state"]["inventory"] == EXPECTED["B"]["inventory"]
    assert [r["intent"] for r in ordinary["rows"][:4]] == EXPECTED["B"]["intents"]
    assert all(not r["timer"] for r in ordinary["rows"])
    # A factual fill cannot be silently relabelled as conditional liquidity.
    inputs["events"][1]["conditional"] = False
    with pytest.raises(Failure, match="recovery_required"):
        replay(ir, inputs)


def test_bar_trigger_and_causal_correction(replay):
    rows = replay("A", bar_case())["rows"]
    assert [r.get("target", r["intent"]) for r in rows] == EXPECTED["bar"]
    assert [r["judged"] for r in rows] == [False, True, False, True, True]
    first, second, third = quotes()[:3]
    prefix = recording([first, second])
    early = replay("B1", prefix)
    change = bar(0, 2, True, 16)
    change.update(at=[0, 1, 51], hlc=[16, 3, 16])
    corrected = replay("B1", recording([first, second, change, third]))["rows"]
    assert early["rows"] == corrected[:2]
    assert [r["intent"] for r in corrected] == ["bid", "bid", "no_trigger", "empty"]
    assert corrected[1]["plan"] == "keep" and corrected[1]["command"] is None
    assert corrected[-1]["width"] == 13 and corrected[-1]["plan"] == "cancel"
    missing = recording([first])
    hole = next(row for row in missing["history"] if row["at"][0] == REPLAY["missing_end_ms"])
    hole["final"] = False
    result = replay("B", missing)["rows"][0]
    assert [result["intent"], result["missing"]] == EXPECTED["missing_bar"]
    assert result["command"] is None
    hole.update(final=True, at=[REPLAY["missing_end_ms"], 1, 1])
    with pytest.raises(Failure, match="noncausal_input"):
        replay("B1", missing)


def test_ties_overdue_and_replaced_timer(replay):
    first, second = quotes()[:2]
    expiry = DEFINITIONS["B1"]["decision"]["ttl_ms"]
    options = {"fill": fill(expiry), "timer": alarm(expiry, first["seq"])}
    for order, want in zip(DATA["tie"], EXPECTED["tie"], strict=True):
        rows = replay("B1", recording([first, *(options[tag] for tag in order)]))["rows"]
        assert [r["intent"] for r in rows[1:]] == want
        assert rows[-1]["inventory"] == 2
        assert sum(r["plan"] == "cancel" for r in rows) == int(order[0] == "timer")
    for when, want in zip(DATA["resume_ms"], EXPECTED["resume"], strict=True):
        events = [first, dict(type="restore", at=stamp(when))]
        result = replay("B1", recording(events))
        timer = result["state"]["timer"]
        assert (timer[1] - when if timer else 0) == want["remaining_ms"]
        assert sum(r["automatic"] for r in result["rows"]) == want["fired"]
        events.append(dict(type="restore", at=stamp(when)))
        assert sum(r["automatic"] for r in replay("B1", recording(events))["rows"]) == want["fired"]
    result = replay("B1", recording([first, second, options["timer"]]))
    assert result["rows"][-1]["intent"] == "superseded"
    assert result["state"]["timer"] == [42, 150]
    with pytest.raises(Failure, match="early_timer"):
        replay("B1", recording([first, alarm(99, 41)]))


def test_prefix_resume_and_cross_market_order(replay):
    inputs = main_case()
    end = next(
        i + 1 for i, e in enumerate(inputs["events"]) if e.get("seq") == REPLAY["restart_after_seq"]
    )
    prefix = replay("B1", {**inputs, "events": inputs["events"][:end]})
    assert replay("B1", inputs)["rows"][:end] == prefix["rows"]
    for i, order in enumerate(DATA["cross"]["orders"]):
        events = cross_case(order)
        rows = replay("M", events)["rows"]
        expected = EXPECTED["cross"]
        assert [r["intent"] for r in rows[2:4]] == expected["updates"][i]
        assert rows[-1]["intent"] == expected["late"]
        proposals = [r for r in rows if r["command"] is not None]
        assert len(proposals) == expected["proposals"][i]
        assert all(r["partial"] and r["market"] == "X" for r in proposals)
        assert rows[:3] == replay("M", {**events, "events": events["events"][:3]})["rows"]
        events["events"].insert(3, dict(type="restore", at=stamp(50)))
        assert [r for r in replay("M", events)["rows"] if r["intent"] != "restored"] == rows


def test_registered_signal_is_an_observation(replay):
    ir = registered()
    intents = [replay(ir, signal_case(t))["rows"][-1]["intent"] for t in DATA["signal_ticks"]]
    assert intents == EXPECTED["registered"]
    events = signal_case(0)["events"]
    result = replay(ir, recording([events[-1], events[0], quotes()[1]]))
    assert [r["intent"] for r in result["rows"]] == ["unavailable", "no_trigger", "unavailable"]
    assert result["rows"][-1]["reason"] == "signal"
    swapped = deepcopy(DEFINITIONS["B1"])
    swapped["ports"][0][1], swapped["ports"][1][1] = swapped["ports"][1][1], swapped["ports"][0][1]
    original = replay("B1", recording([quotes()[0]]))
    for change, key in [
        (dict(DEFINITIONS["B1"], ports=DEFINITIONS["B1"]["ports"][::-1]), "order_reversed"),
        (swapped, "values_swapped"),
    ]:
        result = replay(change, recording([quotes()[0]]))
        assert [original["logical"] == result["logical"], result["rows"][0]["edge"]] == EXPECTED[
            "binding"
        ][key]


def test_scope_epoch_sequence_and_policy_boundary(replay):
    first, second, third = quotes()[:3]
    sample = recording([first])
    for tag, value in [("policy_end", 0), ("capacity", 0)]:
        changed = deepcopy(sample)
        changed["config"][tag] = value
        row = replay("B1", changed)["rows"][0]
        assert row["intent"] == "bid" and row["command"] is None
        assert row["reserved"] == 0
        assert row["blocked"] == ("expired" if tag == "policy_end" else "insufficient_limit")
    assert replay("B1", recording([first, first]))["rows"][1]["intent"] == "duplicate"
    for event, code in [
        (third, "gap"),
        (dict(first, bid=3), "conflict"),
        (dict(second, market="Z"), "wrong_scope"),
        (dict(second, session="late"), "wrong_session"),
        (dict(second, at=[10, 9, 11]), "invalid_time"),
    ]:
        with pytest.raises(Failure, match=code):
            replay("B1", recording([first, event]))
    stale = dict(first, at=[0, 1, 101])
    assert replay("B1", recording([stale]))["rows"][0]["reason"] == "stale_quote"
    with pytest.raises(Failure, match=EXPECTED["errors"][-1]):
        replay("B1", dict(sample, schema=0))


def test_cancel_is_not_release_and_fill_is_not_an_ack(replay):
    first = quotes()[0]
    expiry = alarm(100, first["seq"])
    pending = replay("B1", recording([first, expiry]))["rows"][-1]
    assert pending["command"] == ["C9", "cancel", "O8"] and pending["reserved"] == 1
    final = dict(type="cancel_final", at=stamp(101), id="C9", cumulative=0)
    release = replay("B1", recording([first, expiry, final, final]))["rows"]
    assert release[-2]["available"] == 6 and release[-1]["intent"] == "duplicate"
    with pytest.raises(Failure, match="recovery_required"):
        replay("B1", recording([first, expiry, dict(final, cumulative=1)]))
    later = replay("B1", recording([first, expiry, fill(101), dict(final, cumulative=1)]))["rows"]
    assert later[-1]["used"] == 1 and later[-1]["available"] == 5


def test_cross_carries_independent_working_balances_and_one_risk_limit(replay):
    case = standing_case()
    normal = replay("M", case)
    check_standing(normal["rows"])
    check_standing(replay("M", standing_case(True))["rows"], confined=True)
    assert normal["state"]["markets_state"] == normal["rows"][-1]["markets_state"]
    for n in range(1, len(case["events"])):
        partial = replay("M", {**case, "events": case["events"][:n]})
        assert normal["rows"][:n] == partial["rows"], n
    want = EXPECTED["standing"]
    for key in ["missing_order", "wrong_market", "after_start"]:
        changed = deepcopy(case)
        events = changed["events"]
        if key == "after_start":
            events.insert(1, events.pop(0))
        elif key == "wrong_market":
            events[7]["market"] = "X"  # duplicate ID cannot bypass scope
        else:
            events.pop(0)
        with pytest.raises(Failure, match=want[key]):
            replay("M", changed)
    case["events"][0]["order"] = "O8"
    with pytest.raises(Failure, match="invalid_order"):
        replay("M", case)


def test_old_unseen_quote_cannot_replace_the_book_or_move_its_source_backwards(replay):
    source = DATA["boundaries"]
    expected = EXPECTED["boundaries"]
    events = [
        quote("X", seq, 0, bid, bid + 5)
        for seq, bid in zip(source["positions"], source["bid"], strict=True)
    ]
    for i, event in enumerate(events):
        event["at"][2] = 10 * i
    first = replay("B1", recording(events[:1]))
    prior = replay("B1", recording(events[:2]))
    assert prior["state"]["positions"] == first["state"]["positions"]
    assert prior["state"]["quotes"] == first["state"]["quotes"]
    assert prior["state"]["timer"] == first["state"]["timer"]
    full = replay("B1", recording(events))
    rows = full["rows"]
    assert [r["positions"][0][1] for r in rows] == expected["watermark"]
    assert [r["intent"] for r in rows if not r["judged"]] == expected["skipped"]
    assert all(r["command"] is None for r in rows if not r["judged"])
    assert rows[2]["bid"] == source["bid"][2]
    with pytest.raises(Failure, match="conflict"):
        replay("B1", recording(events + [{**events[-1], "bid": 3}]))
    with pytest.raises(Failure, match="gap"):
        replay("B1", recording(events + [{**events[-1], "seq": 44}]))
    with pytest.raises(Failure, match="wrong_session"):
        replay("B1", recording([events[0], {**events[1], "session": "changed"}]))


def test_expired_replacement_does_not_discard_a_pending_withdrawal(replay):
    source = DATA["boundaries"]["expired"]
    expected = EXPECTED["boundaries"]["expiry"]
    pair = [
        {**quote("X", seq, 0, 4, 9), "at": [0, received, applied]}
        for seq, received, applied in zip(
            source["positions"], source["received_ms"], source["applied_ms"], strict=True
        )
    ]
    ident, expiry = source["timer"]
    timer = alarm(expiry, ident)
    state = replay("B1", recording(pair))["state"]
    assert state["timer"] == source["timer"] and state["quotes"] == []
    rows = replay("B1", recording([*pair, timer, timer]))["rows"]
    assert [r["intent"] for r in rows] == expected["intent"]
    assert rows[1]["reason"] == "stale_quote"
    assert [r["command"][1] for r in rows if r["command"]] == expected["actions"]
    assert [r["reserved"] for r in rows] == expected["held"]
    assert not any(r["automatic"] for r in rows)
    for events in (
        [pair[0], timer, pair[1], timer],
        [*pair, dict(type="restore", at=stamp(expiry + 1))],
    ):
        final = replay("B1", recording(events))
        assert [r["command"][1] for r in final["rows"] if r["command"]] == expected["actions"]
        assert final["state"]["timer"] is None
    cancellation = [r["command"] for r in rows if r["command"]][-1]
    assert cancellation[1:] == ["cancel", "O8"]
    cancelled = dict(type="cancel_final", id=cancellation[0], at=stamp(expiry + 2), cumulative=0)
    result = replay("B1", recording([*pair, timer, timer, cancelled]))
    assert result["rows"][-1]["reserved"] == expected["cancelled"]
