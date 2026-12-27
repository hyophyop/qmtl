"""Contract cases use only the repository's independent inputs and expected results."""

import json
from dataclasses import replace
from decimal import localcontext
from pathlib import Path

import pytest
from qmtl import Binance, Failure, Market
from qmtl_runtime.market_stream import (
    Contiguous,
    Depth,
    DepthRange,
    Hold,
    Pick,
    Quote,
    Reason,
    Route,
    Trade,
    choose,
)


def fixture(name):
    data = json.loads(Path(f"contracts/fixtures/{name}.json").read_text())
    return data["input"], data["expected"]


source, expected = fixture("market_data")
spec, answers = fixture("market_receiver")
race = source["race"]
want = expected["race"]


def test_plan_topology_does_not_add_logical_inputs():
    plans = source["plans"]
    single = [
        Binance.book_ticker(plans["symbols"][0], **kw).latest(50, 1) for kw in plans["single"]
    ]
    assert single[0] == single[1]
    assert [m.source.requested for m in single] == expected["plans"]["single_connections"]
    assert len({m.graph for m in single}) == expected["plans"]["distinct_single_graphs"]
    for invalid in plans["invalid"]:
        with pytest.raises(Failure, match="invalid_input"):
            Binance.book_ticker(plans["symbols"], **invalid)
    grouped = Binance.book_ticker(plans["symbols"], **plans["grouped"]).latest(50, 1)
    assert grouped.source.requested == expected["plans"]["grouped_connections"]
    assert grouped.source.connections == expected["plans"]["per_symbol"]
    assert grouped.graph == "95f7b6efe8eada93dd0fd194dce400bdadd5199b60771cc9d5bb095a69d2b437"
    auto = Binance.book_ticker(spec["symbols"]).latest(50, 1)
    split = Binance.book_ticker(
        spec["symbols"], connections=spec["connections"], shards=spec["shards"]
    ).latest(50, 1)
    assert auto.graph == split.graph == grouped.graph
    assert auto.plan()["groups"] == answers["automatic_groups"]
    assert split.plan()["groups"] == answers["groups"]
    assert split.source.requested == answers["requested"]
    assert Market.parse(split.wire()) == Market.from_plan(split.plan()) == split
    names = [f"S{i}" for i in range(spec["capacities"]["per_connection"] + 1)]
    assert [len(g) for g in Binance.book_ticker(names).groups] == [33, 32]
    with pytest.raises(Failure, match="capacity_exceeded"):
        Binance.book_ticker(names, shards=1)
    with pytest.raises(Failure, match="capacity_exceeded"):
        Binance.book_ticker(names, connections=17)


@pytest.mark.parametrize(
    "invalid,reason", list(zip(spec["rejections"], answers["rejections"], strict=True))
)
def test_refuse_before_open(invalid, reason):
    req = Binance.book_ticker(spec["symbols"], connections=4, shards=2).latest(50, 1).wire()
    key = next(iter(invalid))
    change = {
        "connections": "reception",
        "shards": "reception",
        "ttl_us": "observation",
        "policy": "observation",
        "channel": "source",
        "minimum_bps": "decision",
    }[key]
    (req["reception"] if change == "reception" else req["logical"][change]).update(invalid)
    with pytest.raises(Failure, match=reason):
        Market.parse(req)


@pytest.mark.parametrize(
    "bad",
    [None, True, "x", "", ["BTC/USDT"], ["BTCUSDT@trade"], [""], [], [None], ["ß"], ["A" * 33]],
)
def test_bad_symbol(bad):
    with pytest.raises(Failure, match="invalid_input"):
        Binance.book_ticker(bad)


def pickup(row, index):
    path, gen, u, bid, ask, at, checked = row
    quote = Quote.parse(dict(s="BTCUSDT", u=u, b=str(bid), a=str(ask), B="1", A="1"))
    return Pick(quote, Route(path, gen), race["session"], index, at, checked)


def run_race(*, variant=None):
    rows = race["copies_in_owner_order"][:]
    extra = race["variants"].get(variant, {})
    if "append" in extra:
        rows.extend(extra["append"] if variant != "conflict" else [extra["append"]])
    state = Contiguous(race["last_applied"])
    history = {}
    picks, ignored, delivered, holds = [], [], [], []
    for index, row in enumerate(rows, 1):
        if index == extra.get("invalid_row"):
            with pytest.raises(Failure, match="invalid_input"):
                pickup([*row[:3], -1, *row[4:]], index)
            ignored.append("invalid")
            continue
        msg = pickup(row, index)
        current = Route(
            row[0], extra.get("active_generation_for_2", 1) if index > 8 and row[0] == 2 else 1
        )
        result = choose(
            msg,
            session=race["session"],
            active=current,
            position=state.position,
            previous=history.get(row[2]),
        )
        if isinstance(result, Reason):
            ignored.append(result)
        elif isinstance(result, Hold):
            holds.append(result)
        else:
            picks.append(result)
            history[row[2]] = msg.quote
            state, apply = state.offer(result, capacity=2)
            delivered.append([x.quote.update for x in apply])
            if state.hold:
                holds.append(state.hold)
    return picks, ignored, delivered, holds


def test_first_valid_not_first_clock_and_no_wait_for_the_slow_paths():
    picks, ignored, delivered, holds = run_race()
    assert [p.owner_order for p in picks] == want["selected_rows"]
    assert [p.path.connection for p in picks] == want["connections"]
    assert ignored == [Reason.DUPLICATE] * want["duplicate_copies"]
    assert [p.received_us for p in picks] == want["selected_receipt_us"]
    assert not holds
    assert delivered == [[x] for x in want["applied"]]
    assert picks[-1].received_us + race["ttl_us"] == want["expires_us"]
    assert all(Pick.parse(p.wire()) == p for p in picks)
    assert [
        p.decision(at_us=t, ttl_us=race["ttl_us"], minimum_bps=1)
        for p, t in zip(picks, race["apply_us"], strict=True)
    ] == ["wide", "wide"]


def test_gap_keeps_original_pick_and_retired_path_cannot_win():
    for name, case in want["variants"].items():
        picks, ignored, delivered, holds = run_race(variant=name)
        if name == "malformed_first":
            assert [p.owner_order for p in picks] == case["selected_rows"]
            assert ignored.count("invalid") == case["invalid"]
        if name == "gap":
            assert holds == [Hold(Reason.GAP, case["missing"], case["missing"])]
            assert delivered[-2:] == case["additional_decisions_after_each"]
            assert picks[-2].received_us == 114
        if name == "conflict":
            assert len(picks) == 2 and len(delivered) == 2
            assert holds[0].sealed and holds[0].start == case["conflict_at"]
        if name == "reconnect":
            assert delivered[-1] == case["additional_decisions"]
            assert (
                Reason.RETIRED in ignored
                and picks[-1].path.generation == case["selected_generation"]
            )
    last = picks[-1]
    assert (
        choose(last, session="new", active=last.path, position=0, previous=None).reason
        == Reason.SESSION
    )
    stopped, outputs = Contiguous(39).offer(last, capacity=0)
    assert stopped.hold == Hold(Reason.OVERFLOW, 40) and not outputs


def test_distinct_event_same_values_and_channel_ordering():
    given = source["channels"]
    done = expected["channels"]
    original = Quote.parse(spec["quotes"][0])
    position = given["bookTicker"]["last_u"]
    for i, u in enumerate(given["bookTicker"]["arriving_u"], 1):
        pick = Pick(replace(original, update=u), Route(1, 1), "S", i, 10, 20)
        result = choose(pick, session="S", active=pick.path, position=position, previous=None)
        if isinstance(result, Pick):
            position = result.quote.update
        else:
            assert result == Reason.OLD
    assert position == done["bookTicker"]["current_u"]
    seen = {}
    for tid in given["trade"]["ids"]:
        t = Trade.parse(dict(s="BTCUSDT", t=tid, T=20, p="1", q="1.00", m=False))
        if t.compare(seen.get(t.trade_id)) == t:
            seen[tid] = t
    assert list(seen) == done["trade"]["applied"]
    assert replace(t, buyer_maker=True).compare(t).reason == Reason.CONFLICT
    depth = given["depth"]
    book = Depth(depth["snapshot"])
    positions = []
    for r in depth["ranges"]:
        book = book.offer(DepthRange(*r))
        positions.append(book.position)
    assert positions == done["depth"]["position_after_each"]
    assert book.missing.start == done["depth"]["missing"]
    synced = book.resync(depth["recovery_snapshot"])
    assert not synced.missing and synced.position == done["depth"]["position_after_resync"]
    assert book.offer(DepthRange(43, 47)) == synced


@pytest.mark.parametrize(
    "change",
    [
        {"b": 1},
        {"b": "nan"},
        {"a": "Infinity"},
        {"b": "-1"},
        {"A": "0"},
        {"B": ".12"},
        {"b": "2e-1"},
        {"B": "7 " * 2},
        {"a": "99"},
        {"u": False},
        {"u": 1.2},
        {"extra": "bad"},
    ],
)
def test_malformed_quote(change):
    with pytest.raises(Failure):
        Quote.parse({**spec["quotes"][0], **change})


def test_compare_prices_and_quantity_exactly_and_expire_at_boundary():
    picks = [
        Pick(Quote.parse(d), Route(1, 1), "S", i, t, c)
        for i, (d, t, c) in enumerate(
            zip(spec["quotes"], spec["received_us"], spec["checked_us"], strict=True), 1
        )
    ]
    first, copy, last = picks
    assert first.quote == copy.quote and first.quote.wire() == copy.quote.wire()
    assert first.quote.update != last.quote.update
    conflict = replace(last, quote=Quote.parse(spec["duplicate_conflict"]))
    assert choose(conflict, active=last.path, session="S", position=47, previous=last.quote).sealed
    with localcontext() as ctx:
        ctx.prec = 2
        assert [
            p.decision(at_us=t, ttl_us=spec["ttl_us"], minimum_bps=spec["minimum_bps"])
            for p, t in zip([first, first, last, last], spec["read_at_us"], strict=True)
        ] == answers["read_at"]
