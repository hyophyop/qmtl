"""Cross-check the published examples. No runtime, SDK, storage or order transport."""

import json
from pathlib import Path

import pytest

from scripts.check_design_drift import _extract_traceability_entries

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "contracts/fixtures"


def case(name: str) -> tuple[dict, dict]:
    fixture = json.loads((CASES / f"{name}.json").read_text(encoding="utf-8"))
    return fixture["input"], fixture["expected"]


@pytest.mark.parametrize("locale", ["ko", "en"])
def test_fixture_concepts_belong_to_the_design(locale: str) -> None:
    document = ROOT / "docs" / locale / "architecture/implementation_traceability.md"
    known = {entry["concept_id"] for entry in _extract_traceability_entries(document)}
    for path in CASES.glob("*.json"):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        assert set(fixture) == {"concepts", "input", "expected"}
        assert fixture["concepts"] and set(fixture["concepts"]) <= known, path


def test_same_second_quotes_and_rolling_window() -> None:
    data, expected = case("first_run")
    rows = data["quotes"]
    assert data["columns"] == ["seq", "at_ms", "bid_ticks", "ask_ticks"]
    assert [row[0] for row in rows] == expected["applied"] == list(range(1, 21))
    assert [row[1] for row in rows] == [1700000000000 + 50 * i for i in range(20)]
    assert len({row[1] // 1000 for row in rows}) == 1
    assert data["variants"]["control_interval_ms"] == 1000
    assert expected["variants"]["control_count"] == len(rows)
    assert all((bid, ask) == (100, 101 + (seq - 1) % 5) for seq, _, bid, ask in rows)
    spreads = [ask - bid for _, _, bid, ask in rows]
    assert spreads == expected["spread_ticks"]
    assert data["window"] == expected["mean_denominator"] == 3
    totals = [sum(window) for window in zip(spreads, spreads[1:], spreads[2:])]
    assert [None, None, *totals] == expected["mean_numerators"]
    assert len(totals) == 18
    assert [i for i, s in enumerate(spreads, 1) if s >= data["threshold_ticks"]] == (
        expected["at_or_above_threshold"]
    )


def test_market_data_receipt_selection_and_application() -> None:
    data, expected = case("market_data")
    race, result = data["race"], expected["race"]
    rows = [dict(zip(race["columns"], row, strict=True)) for row in race["copies_in_owner_order"]]
    checked = [row["checked_us"] for row in rows]
    assert checked == sorted(checked)
    assert all(row["received_us"] <= row["checked_us"] for row in rows)
    assert {row["seq"] for row in rows} == {41, 42}
    assert result["applied"] == result["decisions"] == [41, 42]
    assert len(rows) - len(result["decisions"]) == result["duplicate_copies"] == 6
    for i, seq in enumerate(result["decisions"]):
        copies = [(n, row) for n, row in enumerate(rows, 1) if row["seq"] == seq]
        assert sorted(row["connection"] for _, row in copies) == [1, 2, 3, 4]
        assert {(row["bid"], row["ask"]) for _, row in copies} == {(4, 9)}
        position, selected = copies[0]
        assert position == result["selected_rows"][i]
        assert selected["connection"] == result["connections"][i]
        assert selected["checked_us"] <= race["apply_us"][i] < copies[-1][1]["checked_us"]
        (reference,) = (
            row["received_us"] for _, row in copies if row["connection"] == race["reference_connection"]
        )
        earliest = min(row["received_us"] for _, row in copies)
        assert earliest == result["earliest_valid_receipt_us"][i]
        assert selected["received_us"] == result["selected_receipt_us"][i]
        assert reference - earliest == result["earliest_gain_us"][i]
        assert reference - selected["received_us"] == result["selected_gain_us"][i]
    expiry = result["selected_receipt_us"][-1] + race["ttl_us"]
    assert expiry == result["expires_us"] == 150
    restart = race["variants"]["restart"]
    recovery = result["variants"]["restart"]
    assert recovery["expires_us"] == [expiry, expiry]
    assert recovery["apply_after_resume"] == [
        list(range(committed + 1, restart["selected_through"] + 1))
        for committed in restart["committed_through"]
    ]


def test_history_overlap_holes_and_resume() -> None:
    data, expected = case("first_run")
    h, live = data["history"], data["live"]
    assert h == list(range(1, 14)) and live == list(range(12, 21))
    assert sorted(set(h) & set(live)) == expected["duplicates"] == [12, 13]
    assert list(dict.fromkeys(h + live)) == expected["applied"]
    variants, results = data["variants"], expected["variants"]
    delayed = set(h) - {variants["history_delay_seq"]}
    assert results["history_delay"] == {
        "max_seen": max(delayed), "contiguous": min(set(h) - delayed) - 1, "after_repair": max(h)
    } == {"max_seen": 13, "contiguous": 11, "after_repair": 13}
    missing = set(expected["applied"]) - set(h) - (set(live) - {variants["live_gap_seq"]})
    assert missing == {14}
    assert results["live_gap"] == {"hold_at": 13, "missing": 14}
    conflict = variants["conflicting_live_row"]
    assert conflict[0] == 13 and conflict[0] in expected["duplicates"]
    assert conflict != data["quotes"][conflict[0] - 1]
    assert results["conflict"] == {"seq": conflict[0], "complete": False}
    position = variants["restart_after_seq"]
    assert position == max(h)
    assert sum(expected["spread_ticks"][position - 2:position + 1]) == 9
    assert results["restart"] == {"first_new_seq": 14, "first_mean_ticks": 3, "reapplied": []}


def test_tag_query_membership_and_read_revocation() -> None:
    data, expected = case("tag_query")
    refresh, replace, revoke = data["events"]
    assert refresh == {"refresh": "any"}
    assert expected["initial"] == expected["after_refresh"]
    initial = data["catalog"]
    replaced = {k: v for k, v in initial.items() if k != replace["replace"]} | replace["with"]
    tags = set(data["tags"])
    for snapshot, catalog in (("initial", initial), ("after_replace", replaced)):
        matches = expected[snapshot]
        assert matches["any"] == sorted(k for k, v in catalog.items() if tags.intersection(v))
        assert matches["all"] == sorted(k for k, v in catalog.items() if tags.issubset(v))
        assert matches["fixed_one"] == "X" == revoke["revoke_read"]
    assert expected["initial"]["any"] == ["X", "Y"]
    assert expected["initial"]["all"] == ["X"]
    assert expected["initial"]["following_one"] == "X"
    assert expected["after_replace"]["all"] == ["X", "Z"]
    assert expected["after_replace"]["following_one"] == "ambiguous"
    assert expected["after_revoke"]["fixed_one"] == "stopped"


def test_bar_selection_at_receipt_application_and_age_boundaries() -> None:
    data, expected = case("bar_selection")
    assert data["period_ms"] == 60000 and data["fallback_max_age_ms"] == 62000
    assert [cut["at_ms"] for cut in data["cuts"]] == [61999, 62000, 62001, 65000, 65000, 66000]
    for cut, default, fallback in zip(
        data["cuts"], expected["default"], expected["explicit_fallback"], strict=True
    ):
        now = cut["at_ms"]
        ready = {bar["id"]: bar["close_ms"] for bar in data["bars"]
                 if bar["received_ms"] <= now and bar["id"] in cut["applied"]
                 and bar["id"] in cut["final"] and bar["close_ms"] <= now}
        assert default == next((k for k, t in ready.items() if t == now - now % data["period_ms"]), None)
        recent = [k for k, t in ready.items() if now - t <= data["fallback_max_age_ms"]]
        assert fallback == max(recent, key=ready.__getitem__, default=None)
    assert expected["default"] == [None, None, None, None, "B", None]
    assert expected["explicit_fallback"] == ["A", "A", None, None, "B", None]


def test_delayed_consumer_expiry_and_owner_failure():
    clocks, want = case("frozen_quote")
    assert want["shared_valid"] == [
        applied <= computed <= delivered <= done and applied <= frozen <= done
        for applied, computed, frozen, delivered, done in clocks["shared_us"]
    ]
    data, expected = case("strategy")
    source = data["boundaries"]
    result = expected["boundaries"]
    positions = source["positions"]
    assert result["watermark"] == [max(positions[:i + 1]) for i in range(len(positions))]
    assert positions[1] < positions[0] == positions[3] and positions[2] == positions[0] + 1
    row = source["expired"]
    due = row["received_ms"][0] + data["definitions"]["B1"]["decision"]["ttl_ms"]
    assert row["timer"] == [row["positions"][0], due] and row["applied_ms"][1] == due
    expiry = result["expiry"]
    assert expiry["actions"].count("cancel") == 1 and expiry["cancelled"] == 0
    assert expiry["held"] == [data["definitions"]["B1"]["decision"]["lots"]] * len(expiry["intent"])
    startup, cleanup = case("storage_handoff")
    assert startup["startup"]["cancel_requests"] > startup["startup"]["owners"]
    assert cleanup["cleanup"]["closed"] == startup["startup"]["owners"]
    assert cleanup["cleanup"]["retained"] == 0 and cleanup["cleanup"]["responsive"]
    assert not cleanup["cleanup"]["published_on_failure"] and cleanup["cleanup"]["reopens"]


def test_frozen_quote_and_late_external_input() -> None:
    data, expected = case("frozen_quote")
    first, second = data["applied"], data["next_received"]
    times = (first["at_us"], data["freeze_us"], second["at_us"],
             data["computed_us"], data["decision_us"], data["budget_us"])
    assert times == (0, 1, 2, 3, 8, 10)
    assert first["seq"] == expected["source_seq"] == 41
    assert second["seq"] == expected["next_required_seq"] == 42
    assert all(row["ask_ticks"] - row["bid_ticks"] == expected["spread_ticks"] == 5
               for row in (first, second))
    variants, results = data["variants"], expected["variants"]
    assert variants["other_source_seq"] == second["seq"] and results["other_source"] == "reject"
    assert variants["short_budget_us"] < data["decision_us"] == variants["exact_budget_us"]
    assert expected["decision"] == results["exact_budget"] == "in_time"
    assert variants["shared_arrival_us"] > data["budget_us"]
    assert results["short_budget"] == results["shared_arrival"] == "deadline_exceeded"
    assert variants["external_applied_us"] == [0, 3]
    assert results["external"] == [
        "available" if t <= data["freeze_us"] else "unavailable" for t in variants["external_applied_us"]
    ]
    assert variants["invalidate_before_send"] == ["revocation_applied", "new_quote_invalidates_price"]
    assert results["send"] == ["block", "block"]


def test_institutional_approval_and_revocation_are_separate_checks() -> None:
    data, expected = case("authority")
    p, r = data["promotion"], data["revocation"]
    assert p["evaluation_passed"] and p["simulation_passed"] and p["separate_approver"]
    for request, result in zip(p["requests"], expected["promotion_gate"], strict=True):
        independent = request["approver"] not in (None, p["author"])
        in_scope = request["account"] in request["approved_accounts"]
        assert result == ("pass" if independent and in_scope else "block")
    assert [reason is None for reason in expected["promotion_reason"]] == [
        result == "pass" for result in expected["promotion_gate"]
    ]
    assert expected["diagnostic"]["written"] == 0 and not expected["diagnostic"]["authority"]
    assert [reason is None for reason in expected["revocation_reason"]] == [
        result == "pass" for result in expected["revocation_gate"]
    ]
    assert (r["committed"], r["expires"]) == (3, 6)
    assert [sample["check"] for sample in r["cases"]] == [4, 6, 5, 4, 4, 4]
    for sample, result in zip(r["cases"], expected["revocation_gate"], strict=True):
        if sample["max_gap"] is None or not sample["guaranteed"]:
            assert result == "hold"
        else:
            stop = min(sample["applied"], r["expires"])
            assert stop - r["committed"] <= sample["max_gap"]
            assert result == ("pass" if sample["check"] < stop else "block")


def test_reservation_conservation_across_fill_retries_and_cancel() -> None:
    data, expected = case("shared_account")
    assert data["order"]["world"] != data["contender"]["world"]
    assert data["unit_cost"] == 1
    events = data["events"]
    assert events[-1]["type"] == "cancel_final"
    assert events[4]["type"] == "cancel_requested" and events[4]["cancel_authorized"]
    assert events[5] == events[6] and events[5]["type"] == "fill"
    assert expected["duplicate_fills"] == [events[6]["id"]]
    assert events[-1]["cumulative_filled"] == events[5]["quantity"] == 1
    assert expected["used"] == [0] * 5 + [1] * 4
    for event, used, reserved, available, fits in zip(
        events, expected["used"], expected["reserved"], expected["available"],
        expected["contender_fits"], strict=True,
    ):
        assert used + reserved + available == data["capacity"] == 6
        assert reserved == (0 if event["type"] == "cancel_final" else data["order"]["quantity"] - used)
        assert fits is (data["contender"]["quantity"] <= available)
    assert expected["contender_fits"] == [False] * 8 + [True]


def test_recheck_and_competition_for_last_five_units() -> None:
    data, expected = case("shared_account")
    final = data["after_final"]
    for attempt, result in zip(final["attempts"], expected["attempts"], strict=True):
        allowed = attempt["current_grant"] and attempt["within_deadline"]
        assert result == ("reserve" if allowed else "block")
    last = expected["available"][-1]
    assert last == data["contender"]["quantity"] == 5
    assert final["race_orders"] == [["M1", "M2"], ["M2", "M1"]]
    assert expected["race_winners"] == [order[0] for order in final["race_orders"]]
    assert expected["after_winner"] == {"used": 1, "reserved": last, "available": 0}
    assert sum(expected["after_winner"].values()) == data["capacity"]


def test_tied_quotes_retain_size_and_price_changes() -> None:
    data, expected = case("latency_path")
    quotes = data["quotes"]
    assert data["columns"] == ["seq", "received_us", "bid_ticks", "ask_ticks", "ask_size"]
    assert {time for _, time, *_ in quotes} == {0}
    assert [row[0] for row in quotes] == expected["decisions"] == [101, 102, 103]
    sizes = [qty for _, _, bid, ask, qty in quotes if ask - bid == 5]
    assert sizes == expected["size_at_spread_five"] == [3, 1]


def test_remaining_budget_distinguishes_unknown_and_infeasible() -> None:
    data, expected = case("latency_path")
    budget = data["budget"]
    assert budget["external_us"] == [3000, 4000, 4500, None]
    for external, result in zip(budget["external_us"], expected["internal_us"], strict=True):
        if external is None:
            assert result == "unmeasured"
        else:
            remaining = budget["remaining_us"] - budget["margin_us"] - external
            assert result == (remaining if remaining > 0 else "infeasible")


def test_recheck_after_record_wait_and_uncertain_dispatch() -> None:
    data, expected = case("latency_path")
    attempt, result = data["dispatch"], expected["dispatch"]
    allowed = [
        int(row["check_us"] < min(row["revocation_applied_us"], attempt["expires_us"]))
        for row in attempt["after_wait"]
    ]
    assert result["sent"] == result["consumed"] == allowed == [1, 0, 0]
    assert attempt["interrupt_after_consumption"] == [
        "before_first_byte", "partial_write", "accepted_reply_lost"
    ]
    assert result["uncertain"] == {"reserved": attempt["reserved"], "resends": 0, "action": "reconcile"}


def test_rejected_amendment_retains_original_leaves_until_cancellation() -> None:
    data, expected = case("latency_path")
    order, balances = data["amendment"], expected["amendment"]
    first, duplicate = order["fills"]
    assert first == duplicate and first["size"] == 4
    assert order["events"] == [
        "requested", "acknowledged", "fill", "fill", "rejected", "cancel_requested", "cancel_final"
    ]
    assert balances["inventory"] == [0, 0] + [first["size"]] * 5
    for event, held, reserved, released in zip(
        order["events"], balances["inventory"], balances["reserved"], balances["released"], strict=True
    ):
        assert held + reserved + released == order["open"] == 10
        assert released == (6 if event == "cancel_final" else 0)


def test_d3_boundary_reference_and_hypothetical_change() -> None:
    data, expected = case("d3_boundaries")
    changes = []
    for index, ((cut, calendar, limit, rows), want) in enumerate(
        zip(data["cases"], expected["selection_or_reason"], strict=True), start=1
    ):
        closes = {t for t in calendar if t <= cut}
        eligible = {t for t, r, a, f in rows
                    if t in closes and r is not None and r <= cut and a and f}
        exact = max(closes, default=None)
        if limit is None:
            selected = exact if exact in eligible else None
        else:
            selected = max((t for t in eligible if cut - t <= limit), default=None)
            if selected != max((t for t in eligible if cut - t < limit), default=None):
                changes.append(index)
        if selected is not None:
            assert selected == want
        elif not closes:
            assert want == "no_close"
        elif eligible and limit is not None:
            assert want == "expired"
        else:
            received, applied, final = next(
                (row[1:] for row in rows if row[0] == exact), (cut + 1, False, False)
            )
            assert want == (
                "missing_receipt" if received is None else "not_received" if received > cut
                else "not_applied" if not applied else "not_final" if not final else None
            )
    assert changes == expected["hypothetical_strict_changes"]


def test_data_dag_independent_ports_and_availability() -> None:
    data, expected = case("data_dag")
    quote = data["example_quote"]
    standard = dict(data["analyze"]["output"]["spread"]["ports"])
    assert data["publish"]["output"]["storage"] == "questdb@1"
    assert data["analyze"]["output"]["mean"]["last"] == 3
    for ports, value, same in zip(data["ports"], expected["ports"], expected["same_graph"], strict=True):
        bound = dict(ports)
        if len(bound) < len(ports):
            assert (value, same) == ("duplicate_port", None)
        elif set(bound) != {"lhs", "rhs"}:
            assert (value, same) == ("missing_port", None)
        elif not set(bound.values()) <= set(quote):
            assert (value, same) == ("invalid_source_port", None)
        else:
            assert value == quote[bound["lhs"]] - quote[bound["rhs"]]
            assert (standard == bound) is same
    for state, write, read in zip(data["dependencies"], expected["append"], expected["analyze"], strict=True):
        if not state["events"]:
            assert write == read == "events_unavailable"
        elif not state["storage"]:
            assert write == read == "storage_unavailable"
        else:
            assert write == "ready"
            assert read == ("waiting_history" if state["contiguous"] < state["published"] else "ready")


def test_strategy_expectations_are_consistent_before_implementation() -> None:
    data, want = case("strategy")
    base = data["replay"]
    decision = data["definitions"]["B1"]["decision"]
    quotes = base["last_seq"] - base["first_seq"] + 1
    end = base["first_ms"] + (quotes - 1) * base["step_ms"] + decision["ttl_ms"]
    assert [base["last_seq"], end] == want["minimum_5"]["timer"]
    spread = base["ask"] - base["bid"]
    assert decision["minimum"] == spread < base["changed_minimum"]
    assert data["history"]["high"] - data["history"]["low"] == decision["maximum"]
    for limit in (5, 6):
        check = want[f"minimum_{limit}"]
        fills = int(limit <= spread)
        assert check["quotes"] == quotes
        assert check["decisions_before_expiry"] == quotes + fills
        assert check["inventory"] == base["inventory"] + fills
        assert check["fills"] == len(check["commands"]) == fills
    assert want["registered"] == [
        "unavailable" if x is None else "bid" if spread - max(0, x) >= 5 else "empty"
        for x in data["signal_ticks"]
    ]
    cross = data["cross"]
    for order, expected in zip(cross["orders"], want["cross"]["proposals"], strict=True):
        levels = {market: ask - bid for market, _, _, bid, ask in cross["seed"]}
        count = 0
        for event in order:
            market, _, _, bid, ask = cross["updates"][event]
            levels[market] = ask - bid
            count += int(levels["X"] - levels["Y"] >= 2)
        assert count == expected
    assert len(data["variants"]) == len(want["errors"])


def test_predeclared_load_and_missing_denominators() -> None:
    data, want = case("strategy_load")
    tail = data["tail"]
    assert 99 * tail["count"] <= 100 * (tail["count"] - tail["required"])
    assert want["tail_p99_us"] == tail["ordinary_us"]
    assert want["required_p99_us"] == tail["dispatch_us"] > data["normal"]["period_us"]
    missing = want["missing_variant"]
    assert missing["denominator"] == tail["required"]
    assert missing["complete"] + tail["dropped"] + tail["incomplete"] == tail["required"]
    assert want["blocked_variant"]["denominator"] + tail["revoked"] == tail["required"]
    plan = data["placement"]
    a, b = plan["lower_fraction"]
    rows = sorted(plan["samples"])
    assert rows[0] == want["min_savings_us"]
    assert rows[(len(rows) * a + b - 1) // b - 1] == want["lower_quartile_us"]


def test_recording_service_reconciliation_and_fill_cuts() -> None:
    data, expected = case("recording_service")
    _, strategy = case("strategy")
    fills = data["mixed_fill"]
    assert [
        fills["target"] - owned - rest if iv == ov else "mixed_fill"
        for iv, owned, ov, rest in fills["cuts"]
    ] == expected["additional"]
    issued = len(strategy["minimum_5"]["commands"])
    assert expected["commands_at_stop"] == [
        issued if stage in ("first_record", "reconciled") else 0 for stage in data["stops"]
    ]
    assert expected["commands_after_retry"] == [issued] * len(data["stops"])
    assert data["withdrawal"]["delayed_version"] < expected["withdrawal"]["version"]
    assert not expected["withdrawal"]["allowed"] and not expected["trading"]


def test_dispatch_commit_and_channel_controls() -> None:
    request, expected = case("dispatch_recovery")
    assert [int(x is None) for x in expected["declined"]] == expected["consumed"]
    assert len(request["changes"]) == len(expected["consumed"])
    times = request["activation"]
    offsets = [t-times["received_us"] for t in times["check_us"]]
    assert expected["active"] == [t >= request["rule"]["delay_us"] for t in offsets]
    assert expected["cancellable"] == [t >= request["rule"]["cancel_after_us"] for t in offsets]
    assert expected["after_loss"]["reserved"] == request["limit"]
    assert expected["amend_leaves"] + request["cancel"]["applied_fill"] == expected["amend_total"]
    market, rows = case("market_channels")
    assert len(set(market["sha256"].values())) == 8
    assert sum(sum(pair) for pair in rows["rows"].values()) == 114612189
    assert rows["07.book_ticker.last"]["inclusive_50us"]-rows["07.book_ticker.last"]["strict_50us"] == 2
    for name in ["12.book_ticker.first", "12.book_ticker.last", "12.quotes.last"]:
        total, short, long, price, reappeared = rows[name]
        assert 0 <= long <= short <= total
        assert 0 <= reappeared <= price <= total


def test_placement_and_attribution_examples() -> None:
    raw, expected = case("placement")
    all_costs = {
        first + second: raw["cost"][i][j]
        for i, first in enumerate(raw["placements"])
        for j, second in enumerate(raw["placements"])
    }
    allowed = {name: cost for name, cost in all_costs.items() if name not in raw["late"]}
    assert min(allowed, key=allowed.get) == expected["exhaustive"]["chosen"]
    single = expected["single"]
    assert sorted(set(allowed) - set(single["tested"])) == single["missed"]
    assert min(allowed[k] for k in single["tested"]) - min(allowed.values()) == single["gap"]
    reader = raw["buffer"]
    history, capacity = reader["positions"], reader["capacity"]
    optional = expected["bounded"]["optional"]
    assert optional["retained"] == history[-capacity:]
    assert optional["lost"] == [i for i in history[:-capacity] if i > reader["last_B"]]
    data, controls = case("joint_order")
    for path in data["paths"] + ["common"]:
        for row in controls[path]:
            assert sum(row) == data["limit"]
            assert all(n >= 0 for n in row)
            assert row[0]+row[2] <= 8 and row[1]+row[3] <= 4
    assert [controls["slots"].count(actor) for actor, _ in data["orders"]] == [8,4]


def test_membership_windows_are_closed_at_the_recorded_cut() -> None:
    inputs, expected = case("subscription")
    catalog = {name: (version, set(tags)) for name, version, tags, _ in inputs["catalog"]}
    publications = {name: [] for name in catalog}
    for stage, rows, visible in zip(
        ["first", "second", "last"], ["before", "after", "late"], inputs["visible"], strict=True
    ):
        if stage == "second":
            switch = expected["switch"]
            assert switch["either"] == [[k, catalog[k][0], len(publications[k])] for k in ["X","Y"]]
            assert switch["next"] == [[k, catalog[k][0], len(publications[k])+1] for k in visible]
            assert not publications["Z"] and len(publications["X"]) == inputs["window"]
        for key, position, spread in inputs[rows]:
            assert position == len(publications[key])+1
            publications[key].append(spread)
        for query, match, cardinality, membership, tags in inputs["queries"]:
            possible = [k for k in visible if (
                set(tags) <= catalog[k][1] if match == "all" else set(tags) & catalog[k][1]
            )]
            if membership == "fixed":
                possible = ["X"] if "X" in visible else []
            sums = [sum(publications[k][-inputs["window"]:]) for k in possible]
            if not possible or (cardinality == "one" and len(possible) != 1):
                assert expected[stage][query] is None
            else:
                assert expected[stage][query] == sums
    assert expected["lease"]["new"] == inputs["first_producer"]+1
    assert expected["lease"]["tail"] == publications["X"][1:3]
    costs = inputs["subscription_cost"]
    for option, extra in [("subscribe", costs["delivery"]+costs["store"]), ("independent", costs["independent"])]:
        assert expected["cost"][option] == [extra, costs["existing"]+extra]


def test_account_action_orders_and_coexistence() -> None:
    data, want = case("account_actions")
    old, new = data["initial"][2], data["replacement"][2]
    _, fill, duplicates = data["fill"]
    assert duplicates == 2 and data["hedge"][2] == fill
    count = data["runs_per_cell"]
    assert data["order"] == data["sync"] + data["sync"][::-1]
    assert want["process_wal_eligible"] == [k=="process" for k in data["failure_scope"]]
    assert data["comparison_cycles"]*len(data["order"]) == count
    for which, limit in data["paths"].items():
        expected = want[which]
        assert data["competitor"][2] > limit-old
        for step in ("at_fill","at_cancel","at_final","end"):
            used, reserved, available, _ = expected[step]
            assert used + reserved + available == limit and available >= 0
        assert expected["at_fill"][0] == fill
        assert expected["at_fill"][1] == old-fill+(new if which=="overlap" else 0)
        assert expected["end"][1] == {"hedge":fill,"withdrawn":0}.get(which,new)
        if which in ("after_final","overlap"):
            assert (old+new<=limit) is (which=="overlap")
            assert expected["commands"] == ["O","M","C","R"]
        else:
            assert ("H" in expected["commands"]) is (which=="hedge")
            # Both paths reserve. Issue or release each advances the account once.
            assert expected["at_cancel"][3] == expected["at_fill"][3] + 3
            assert expected["at_final"][3] == expected["at_cancel"][3]+1
    full = count*sum(len(want[p]["commands"]) for p in data["paths"])
    assert full == want["all_commands_per_sink"]
    assert full - count*len(want["withdrawn"]["commands"]) == want["ordinary_commands_per_sink"]
    assert count == want["justified_hedge_blocks_per_sink"]


def test_handoff_never_extends_prior_recording_authority() -> None:
    data, want = case("recording_service")
    change = data["relocation"]
    outcomes = want["after_relocation"]
    assert change["source_owner"] != change["target_owner"]
    assert outcomes["commands"] == want["commands_at_stop"]
    assert all(want["same_owner_retry"]) and not any(outcomes["allowed"])
    for phase, state, qty in zip(data["stops"], outcomes["state"], outcomes["retained_at_withdrawal"], strict=True):
        assert state == ("complete" if phase == "reconciled" else "authority_changed")
        assert qty == int(phase == "first_record")
    assert outcomes["additional_on_resume"] == 0 and outcomes["new_commands"] == 1
    assert not outcomes["trade"]


def test_delegation_precharges_then_releases_only_reconciled_liability() -> None:
    data, want = case("delegation")
    n = data["limit"]
    for i, (_, initial, orders) in enumerate(data["work"]):
        assert sum(initial) <= n
        assert orders == want["independent"][i]
        for label, (a, b) in zip(("central", "central_reverse"), data["orders"], strict=True):
            accepted = [0, 0]
            accepted[a] = orders[a]
            if orders[b] <= n - orders[a]:
                accepted[b] = orders[b]
            assert accepted == want[label][i]
        short = [max(0, q - line) for q, line in zip(orders, initial, strict=True)]
        assert sum(k > 0 for k in short) == want["delegated_extra_requests"][i]
        extra = [s if s <= n - sum(initial) else 0 for s in short]
        assert sum(k > 0 for k in extra) == want["delegated_extra_successes"][i]
        actual = [q if q <= a + d else 0 for q, a, d in zip(orders, initial, extra, strict=True)]
        assert actual == want["delegated"][i]
        assert sum(initial) + sum(extra) - sum(actual) == want["delegated_unused"][i]
    desk = data["desk"]
    for (a, b), amounts in zip(data["orders"], want["desk"], strict=True):
        assert amounts[a] == desk["requests"][a] and amounts[b] == 0
        assert sum(amounts) <= desk["limit"] < sum(desk["requests"])
    r = data["recovery"]
    assert want["lease_checks"] == ["granted" if t < r["lease_until"] else "expired" for t in r["at"]]
    assert n - r["line"] == want["open_available"] == want["after_fill"]["available_parent"]
    assert r["locked"] - r["fill"] == want["after_fill"]["pending"]
    assert n - r["fill"] == want["after_reconciliation"]["available_parent"]


def test_cross_restores_one_confirmed_order_without_issuing_it() -> None:
    data, want = case("strategy")
    initial, expected = data["standing"], want["standing"]
    limit, confined = initial["risk_limits"]
    assert confined == initial["start"]["lots"]
    assert len(expected["commands"]) == 1 and expected["commands"][0][2] == "X"
    assert 0 == expected["confined"]["available"] == confined - initial["start"]["lots"]
    old = expected["after_x"]
    applied = set()
    for (market, order, fill, qty, _), row, result in zip(
        initial["fills"], expected["after_fills"], expected["notices"], strict=True
    ):
        identity = (market, order, fill)
        amount = 0 if identity in applied else qty
        assert result == ("duplicate" if not amount else "no_trigger")
        applied.add(identity)
        i = 2 * int(market=="Y")
        assert row[i] == old[i] + amount and row[i+1] == old[i+1] - amount
        assert row[4] == old[4] + amount and row[5] == row[1]+row[3]
        assert sum(row[4:]) == limit
        old = row


def test_campaign_cuts_and_balances() -> None:
    data, want = case("campaign")
    sample, _ = case("strategy")
    quotes = sample["replay"]
    one = want["simulation"]
    assert one["quotes"] == quotes["last_seq"] - quotes["first_seq"] + 1
    assert one["applied"] == one["quotes"] + len(quotes["fill"]["notices_ms"]) + 1
    assert one["inventory"] == quotes["inventory"] + quotes["fill"]["lots"]
    assert data["warmup"] == sample["history"]["length"]
    assert len(data["actions"]) == len(want["phases"]) == len(want["active"])
    assert [i for i, active in enumerate(want["active"]) if active] == [4]
    price = data["unit"] * data["mark_ticks"]
    for key, trades in (("normal",2),("incident",1)):
        orders, fills, reserve, cash, quantity, fees, net, assets = want[key]
        assert orders == fills == trades and reserve == 0
        assert fees == trades * data["fee"] and net == -fees
        assert quantity == 2 * data["opening_lots_per_slot"] + fills
        assert cash == data["cash"] - fills * price - fees
        assert assets == cash + quantity * price == data["cash"] + 2 * price + net
    assert not want["trade"] and want["reissued"] == 0


def test_rebalancing_freezes_and_shrinkage() -> None:
    data, want = case("rebalancing")
    assert data["schema"] == case("world_book")[0]["scope"]
    assert data["cut"] - data["observed"] == data["ttl"]
    a, b = data["owners"]
    assert a["performance"] * b["volatility"] > b["performance"] * a["volatility"]
    assert sum(want["limits"]["concentrated"]) == data["factor_limit"]
    assert sum(want["limits"]["independent"]) * data["unit_cost"] == data["liquid"]
    assert want["concentrated_cost"] == 6 * data["cost_per_change"]
    for action, (version,limit,used,reserved,available,excess) in zip(data["actions"],want["rows"],strict=True):
        assert version == data["plan"]["allocation_version"] + int(action not in ("plan","approve"))
        assert limit - used - reserved == available - excess
        assert min(available,excess) == 0
    assert want["rows"][2] == want["rows"][3]
    assert want["rows"][-2][2:] == [1,3,0,1]


def test_overlapping_stop_scope_is_independent_of_delivery() -> None:
    data, result = case("campaign")
    sample = data["overlapping_stops"]
    expected = result["overlapping_stops"]
    accounts = dict(sample["runs"])
    included = set()
    seen = set()
    for i, (key, scope, anchor) in enumerate(sample["requests"]):
        assert key not in seen
        seen.add(key)
        members = {
            slot for slot, account in accounts.items()
            if slot == anchor or scope == "world" or (scope == "account" and account == accounts[anchor])
        }
        assert sorted(members) == expected["selected"][i]
        done = set(expected["acknowledged_before"][i])
        assert done <= included
        assert sorted(members - done) == expected["pending_at_receipt"][i]
        if "A" in members:
            included |= members
        assert sorted(included) == expected["visible_from_A"][i]
    assert sorted(included) == sorted(accounts) and expected["deliveries_per_run"] == 1


def test_account_boundaries_and_statement_repairs() -> None:
    request, result = case("campaign")
    scope = request["scoped_damage"]
    assert result["scoped_stop"]["committed"] == [
        slot for slot, account, _ in scope["runs"] if account == scope["target"]
    ]
    assert all(account != scope["target"] for _, account, seal in scope["runs"] if seal == "damaged")
    data, expected = case("world_book")
    held = data["repairs"]["held_fee"]
    order, cost, statement = held["events"]
    cash = held["cash"] - cost[2]
    assert statement[3:] == [cash, 0, cost[2], 0, 0]
    assert expected["repairs"]["held_fee"]["cash_available"] == cash - order[3] * order[4] < 0
    reversal = data["repairs"]["reversal"]
    request, prior, bust, mark, correction, statement = reversal["events"]
    assert correction[2] == bust[1] and correction[5::2] == [0, 0]
    due = prior[3] * prior[4] + prior[5]
    remainder = request[3][0][1] - prior[3]
    assert statement[3:] == [reversal["cash"], prior[3], prior[5], 0, due]
    assert expected["repairs"]["reversal"] == {
        "book": [reversal["cash"], prior[3], remainder, 0, 0, due, prior[5], 0],
        "outstanding": {request[1]: remainder},
        "cash_available": reversal["cash"] - due - remainder * (request[4] + request[5]),
        "nav": reversal["cash"] - due + prior[3] * mark[2],
    }


def test_imported_transfers_preserve_a_cash_shortfall() -> None:
    data, expected = case("world_book")
    assert data["repairs"]["partial_funding"]["events"][:3] == data["repairs"]["held_fee"]["events"]
    for name in ("partial_funding", "withdrawal"):
        sample = data["repairs"][name]
        order, *earlier, transfer, statement = sample["events"]
        fees = sum(entry[2] for entry in earlier if entry[0] == "fee")
        change = transfer[2]
        cash = sample["cash"] + change - fees
        assert statement[3:] == [cash, 0, fees, 0, 0]
        available = cash - order[3] * order[4]
        assert available < 0 and change != 0
        assert expected["repairs"][name] == {
            "book": [cash, 0, order[3], 0, 0, 0, fees, change],
            "nav": cash,
            "cash_available": available,
            "outstanding": {order[1]: order[3]},
        }


def test_book_transfer_and_settlement() -> None:
    data, want = case("world_book")
    assert len(data["events"]) == len(want["rows"])
    assert want["rows"][2] == want["rows"][3]
    assert want["rows"][2][0] - want["rows"][2][5] == want["rows"][5][0]
    assert want["rows"][7][0] + want["rows"][7][4] == want["rows"][8][0]
    assert [sum(column) for column in zip(*want["by_owner"].values(),strict=True)] == want["world"]
    for lots, flow, realized, unrealized, fees, net in want["by_owner"].values():
        assert net == realized + unrealized - fees == flow + lots * data["events"][-1][-1]
    assert want["nav"] == want["cash"] + want["world"][0]*1150
    assert want["nav"] - data["cash"] - want["external"] == want["world"][-1]
    fixed = want["corrected"]
    assert fixed["net"] == want["world"][-1] + 1150 - fixed["payable"]
    assert not fixed["confirmed"] and want["differences"][-1] == [0]*5
    assert sum(want["offset"]["internal"]) == sum(want["offset"]["cash_transfer"]) == 0
    assert sum(want["offset"]["ending_lots"]) == sum(data["opposite"]["inventory"]) + 2


def test_counterfactuals_reprice_each_fixed_opportunity() -> None:
    data, want = case("contribution")
    b,a=data["offers"]
    fee=data["fee_per_lot_per_leg"]
    assert data["late"]["delay_ms"] > data["deadline_ms"]
    for name,row in want["runs"].items():
        x,y,cost,net,cash,drawdown,over,short,missed,late,estimate=row
        assert cost == 2*(x+y)*fee
        assert net == x*(a["exit"]-a["buy"]) + y*(b["exit"]-b["buy"]) - cost
        assert cash == data["cash"]+net
        assert x*(a["buy"]+fee) + y*(b["buy"]+fee) <= data["cash"]
        assert drawdown == x*(a["buy"]+fee-a["mark"]) + y*(b["buy"]+fee-b["mark"])
        assert over == (100 if drawdown>data["drawdown_limit"] else 0)
        assert short==int(missed>0) and late==int("without_A" not in name)
        assert estimate==late*(data["late"]["exit"]-data["late"]["buy"]-2*fee)
    for actor,(_,_,hold,flex) in want["by_owner"].items():
        for policy,delta in (("cash",hold),("reassign",flex)):
            assert want["runs"]["included"][3] - want["runs"][f"without_{actor}_{policy}"][3] == delta
    assert want["by_owner"]["B"][-1] < 0 < want["by_owner"]["B"][-2]
    assert not want["automatic_reallocation"]


def test_campaign_assignment_and_statement_provenance() -> None:
    data, expected = case("campaign")
    a, b = data["activation_limits"]
    capacity = data["account_limit"]
    assert max(a, b) <= capacity < a + b
    unresolved = data["opening_lots_per_slot"] + expected["partial"]["stopped_reserve"]
    assert unresolved == expected["simulation"]["inventory"]
    charges = [a, a, a, unresolved, unresolved + b, unresolved + b]
    assert expected["limit_path"] == [[used, capacity - used] for used in charges]
    sample, book = case("world_book")
    source, imported = sample["import"], book["imported"]
    rows = sample["events"] + sample["unassigned"]
    assert imported["rows"] == source["end_offsets"]
    assert [len({r[1] for r in rows[:end]}) for end in imported["rows"]] == imported["unique"]
    assert imported["revisions"] == list(range(1, len(imported["rows"]) + 1))
    assert imported["collector"] == source["actor"]
    assert all(r[2] == source["source"] for r in rows if r[0] == "statement")
    assert [r[3] for r in rows if r[0] == "correct"] == [imported["correction_author"]]
    assert imported["can_reserve"] is False


def test_fit_forecast_grade_are_chronological_and_independently_derived():
    from collections import defaultdict
    from fractions import Fraction

    data, expected = case("forecast")
    fit = data["fit"]
    prediction = data["forecast"]
    grade = data["grade"]

    def train(quotes):
        buckets = defaultdict(list)
        labels = []
        for source, target in zip(quotes, quotes[1:]):
            seq, event, received, applied, bid, ask = source
            future, at, rx, available, price, _ = target
            assert event <= received <= applied < at <= rx <= available <= fit["completed_ms"]
            assert at == event + fit["horizon_ms"] and future == seq + 1
            labels.append([seq, at, available, ask - bid, price > bid])
            buckets[ask - bid].append(price > bid)
        return (
            labels,
            {k: Fraction(sum(v), len(v)) for k, v in buckets.items()},
            [[k, sum(v), len(v)] for k, v in sorted(buckets.items())],
        )

    labels, table, counts = train(fit["quotes"])
    assert labels == expected["labels"]
    assert counts == expected["buckets"]
    assert max(row[2] for row in labels) == expected["last_available_ms"]
    seq, event, received, applied, bid, ask = prediction["quote"]
    future, at, rx, known, price, _ = grade["quote"]
    assert fit["completed_ms"] <= prediction["cut_ms"]
    assert event <= received <= applied <= prediction["cut_ms"] < at <= rx <= known <= grade["cut_ms"]
    assert at == event + fit["horizon_ms"] and future == seq + 1

    def exact(number):
        return [number.numerator, number.denominator]

    score = table[ask - bid]
    assert expected["score"] == dict(
        unit="probability", target=fit["method"], horizon_ms=at - event, rate=exact(score)
    )
    assert expected["grade"] == dict(
        origin=seq,
        target_ms=at,
        available_ms=known,
        rise=price > bid,
        brier=exact((score - int(price > bid)) ** 2),
    )

    corrected = data["correction"]
    assert corrected["version"] > data["series"]["version"]
    second = [corrected["quote"] if row[0] == corrected["quote"][0] else row for row in fit["quotes"]]
    _, revised, _ = train(second)
    p = revised[ask - bid]
    assert expected["corrected"]["rate"] == exact(p)
    assert expected["corrected"]["brier"] == exact((p - int(price > bid)) ** 2)
    assert table[ask - bid] != p

    policy = prediction["policy"]
    account = prediction["account"]
    owned = account["position"]["lots"]
    for ticks, value, direction, target, side, size in expected["by_spread_without_orders"]:
        p = table[ticks]
        assert exact(p) == value
        assert {
            "flatten": 0,
            "decrease": policy["size"]["down_to"],
            "hold": None,
            "increase": policy["size"]["up_to"],
        }[direction] == target
        if direction == "increase":
            assert p * 10_000 >= policy["increase_bps"]
            assert side == "buy" and size == target - owned
        elif direction in ("decrease", "flatten"):
            assert p * 10_000 <= policy["decrease_bps"]
            assert (direction == "flatten") == (p * 10_000 <= policy["flatten_bps"])
            assert side == "sell" and size == owned - target
        else:
            assert policy["decrease_bps"] < p * 10_000 < policy["increase_bps"]
            assert side is None and size == 0
    wanted = expected["target"] - owned
    assert expected["intent"] == dict(policy["order"], side="buy", lots=wanted)
    standing = account["orders"]["standing"]
    assert standing["status"] == "live" and standing["side"] == "buy"
    assert expected["proposal"] == dict(expected["intent"], lots=wanted - standing["lots"])
    assert account["orders"]["fills"] == account["position"]["fills"]
    assert (owned + 1) + (standing["lots"] - 1) + expected["proposal"]["lots"] == expected["target"]
    after = expected["after_one_fill"]
    assert after["held"] == owned + 1 and after["remaining"] == standing["lots"] - 1
    assert after["intent"] == expected["target"] - after["held"]
    assert after["proposal"] == after["intent"] - after["remaining"] == expected["proposal"]["lots"]
    half = 10_000 * table[3]
    for flatten, decrease, increase, direction in data["threshold_ties"]:
        assert 0 <= flatten < decrease < increase <= 10_000
        assert {"increase": increase, "decrease": decrease, "flatten": flatten}[direction] == half
    assert len(dict(expected["blocked"])) == len(expected["blocked"])
    assert len(dict(expected["plans"])) == len(expected["plans"])


def test_source_repair_preserves_the_observed_edition_independently_of_request_id():
    from fractions import Fraction

    data, expected = case("forecast")
    damage, integrity = data["damage"], expected["integrity"]
    original = {q[0]: q for q in data["fit"]["quotes"]}
    corrected = data["correction"]["quote"]
    at = damage["affected"]
    assert list(original) == damage["committed"]
    assert at == corrected[0] and original[at] != corrected
    assert not set(original).intersection(q[0] for q in damage["extensions"])

    def one_tick(rows):
        rises = [rows[i + 1][4] > q[4] for i, q in rows.items() if i + 1 in rows and q[5] - q[4] == 1]
        return Fraction(sum(rises), len(rises))

    restored = one_tick(original)
    revised = one_tick({**original, at: corrected})
    assert restored == Fraction(*integrity["restored"]) == Fraction(2, 3)
    assert revised == Fraction(*integrity["revised"]) == Fraction(1, 3)
    assert set(damage["faults"]) == {"missing_check", "altered_check", "missing_result"}
    assert integrity["unverified"] == "recovery_required"
    assert integrity["new_rows"] == 0 and integrity["orders"] == []
    assert integrity["unaffected"] == "complete"
    assert integrity["changed_when_healthy"] == "source_conflict"


def test_disjoint_history_preserves_one_time_grid_in_any_submission_order():
    data, want = case("forecast")
    windows = data["windows"]
    checks = want["window_checks"]

    def coherent(names):
        rows = sorted(q for key in names for q in windows[key])
        assert all(q[1] <= q[2] <= q[3] <= windows["completed_ms"] for q in rows)
        assert len({q[0] for q in rows}) == len(rows)
        # Whole-history derivation, independent of incremental insertion.
        grid = {row[1] - data["fit"]["horizon_ms"] * row[0] for row in rows}
        ordered = all([r[i] for r in rows] == sorted(r[i] for r in rows) for i in [2, 3])
        return len(grid) == 1 and ordered

    assert windows["left"] == data["fit"]["quotes"][-2:]
    assert windows["middle"] == [data[k]["quote"] for k in ("forecast", "grade")]
    assert windows["tie"][-1][2:4] == windows["right"][0][2:4]
    for key in windows.keys() - {"completed_ms"}:
        assert coherent([key])
    for steps in checks["admitted"]:
        assert coherent(steps)
    for steps in checks["conflicts"]:
        assert coherent(steps[:-1]) and not coherent(steps)
    assert (checks["state"], checks["stage"], checks["new_rows"]) == (
        "source_conflict",
        "research_time",
        0,
    )
    assert checks["missing_neighbour"] == checks["inconsistent_edition"] == "recovery_required"


def test_recording_continuation_has_one_committed_effect_in_both_orders():
    data, want = case("recording_continuation")
    actions, outcomes = case("account_actions")
    assert want["committed_rows"] == [len(data["prepared"]) + n for n in (0, 1, 1, 1)]
    assert want["reserved"] == [data["quantity"]] * len(data["steps"])
    assert want["commands"] == [0, 1, 0, 0] and want["commands_on_damage"] == 0
    paired = data["paired"]
    assert set(paired["paths"]) == set(actions["paths"])
    assert paired["sinks"] == actions["sinks"] and paired["sync"] == "full"
    assert paired["order"] == ["base", "candidate", "candidate", "base"]
    repetitions = len(paired["sinks"]) * paired["cycles"] * paired["order"].count("base")
    assert want["paired"]["episodes_per_build"] == repetitions * len(paired["paths"])
    sends = repetitions * sum(len(outcomes[name]["commands"]) for name in paired["paths"])
    assert want["paired"]["commands_per_build"] == sends
    # A replacement needs a cancel and a new order. It counts as one required decision.
    assert want["paired"]["required_per_build"] == sends - 2 * repetitions


def test_confirmation_depends_on_the_responsible_owner():
    data, expected = case("confirmation_failures")
    order, replay = case(data["recording"]["source"])
    execution = expected["recording"]
    assert execution["entries"] == execution["position"] == replay["committed_rows"]
    assert execution["sent"] == replay["commands"]
    assert execution["reserved"] == [order["quantity"]] * len(data["steps"])
    study = data["study"]
    source, _ = case(study["source"])
    quotes = source[study["operation"]]["quotes"]
    assert 1 < study["point"] < len(quotes)
    check = expected["study"]
    n = len(data["steps"])
    assert check["states"] == [expected["held"]] + ["complete"] * (n - 1)
    assert check["receipt_count"] == [1] * n
    assert check["confirmation_count"] == [0] + [1] * (n - 1)
    for owner, already_committed in (("dag", 0), ("gateway", 1)):
        results = [already_committed] + [1] * (n - 1)
        assert check[owner]["results"] == results
        assert check[owner]["points"] == [len(quotes) * count for count in results]


def test_later_study_saves_cannot_replace_prior_evidence():
    data, expected = case("study_append")
    series, _ = case(data["source"])
    n = len(data["steps"])
    assert expected["states"] == ["recovery_required"] + ["complete"] * (n - 1)
    previous = series["fit"]["quotes"]
    assert data["point"] in [q[0] for q in previous]
    for size, stage in enumerate(data["stages"], 2):
        want = expected[stage]
        assert want["receipts"] == [size] * n
        assert want["confirmations"] == [size - 1] + [size] * (n - 1)
        quote = series[stage]["quote"]
        assert quote[0] == previous[-1][0] + 1
        # A failed Gateway confirmation leaves the DAG owner's new rows intact.
        for owner, committed in (("dag", 0), ("gateway", 1)):
            assert want[owner]["results"] == [size - 1 + committed] + [size] * (n - 1)
            points = len(previous)
            assert want[owner]["points"] == [points + committed] + [points + 1] * (n - 1)
        previous = [*previous, quote]


def test_only_a_matching_receipt_can_start_a_run():
    data, want = case("receipt_confirmation")
    dags, service = case(data["source"])
    _, observed = case(data["prices"])
    assert dict(dags["analyze"]["output"]["spread"]["ports"]) == dict(dags["ports"][0])
    assert data["reversed"] == dags["ports"][1]
    assert service["same_graph"][1] is False
    assert service["submit_retry"][1:] == [want["reordered_tags"], want["reordered_ports"]]
    counts = [0] + [1] * (len(data["steps"]) - 1)
    assert want["new_execution_counts"] == want["new_receipt_counts"] == counts
    assert want["first_spreads"] == observed["spread_ticks"][:3]
    assert want["third_numerator"] == sum(want["first_spreads"]) == observed["mean_numerators"][2]



def test_service_readiness_includes_waiting_for_the_complete_response():
    data, want = case("startup")
    observations = data["observations"]
    limits = data["limits_ms"]
    expected = []
    for target, elapsed, state, cancelled in observations:
        if cancelled:
            expected.append("cancelled")
        elif state == "exited":
            expected.append("startup_exited")
        elif elapsed >= limits[target]:
            expected.append("startup_timeout")
        else:
            expected.append(state)
    assert expected == want["decisions"]
    start = data["first_probe_ms"]
    assert start < min(data["reply_ms"]) < limits["questdb"]
    remaining = limits["questdb"] - start
    assert want["after_reply"] == [
        "ready" if end - start < remaining else "startup_timeout" for end in data["reply_ms"]
    ]
    assert want["before_start"] == ["address_in_use", "startup_failed"]
    assert all(count == 0 for count in want["restart"].values())


def test_policy_revisions_count_changes_and_guard_current_results():
    data, want = case("read_permission")
    assert data["subject"] != data["other"]
    assert want["initial"] == [True, 1]
    values = [want["initial"][0], *data["change"]]
    assert all(type(read) is bool for read in values)
    changed = [a != b for a, b in zip(values[:-1], values[1:], strict=True)]
    assert want["after_change"] == [
        [read, 1 + sum(changed[:i])] for i, read in enumerate(data["change"], start=1)
    ]
    assert want["observed"] == [
        "current" if len(set(revisions)) == 1 else "permission_changed"
        for revisions in data["observed"]
    ]
    allowed, first = want["initial"]
    restored, final = want["after_change"][-1]
    assert restored and allowed and final > first
    assert want["older_approval"] is (first == final)
    assert all(value == 0 for value in want["after_restore"].values())


def test_lineage_damage_covers_direct_and_transitive_dependencies():
    data, expected = case("study_lineage")
    steps = data["steps"]
    assert steps == ["fit", "forecast", "grade"]
    assert sorted(data["dependencies"]) == sorted(
        [ancestor, child]
        for i, child in enumerate(steps)
        for ancestor in steps[:i]
    )
    assert {"lose_result", "change_result", "replace_result"} == set(data["faults"]["dag"])
    replacement = data["replacement"]
    source, study = case(data["source"])
    assert replacement["delta_ms"] != 0
    assert source["fit"][replacement["fit"]] == source["fit"]["completed_ms"]
    assert study["grade"][replacement["forecast"]] == study["grade"]["target_ms"]
    # The fresh request uses the very same quotes as a completed descendant.
    # A successful retry adds one result and its confirmation, no new quotes.
    before, after = (expected[k] for k in ("held_writes", "recovered_writes"))
    assert before == {"receipts": 1, "reports": 0, "results": 0, "points": 0}
    assert after == {**before, "reports": 1, "results": 1}
    assert expected["held"] == study["integrity"]["unverified"]
    assert expected["orders"] == len(study["integrity"]["orders"]) == 0
    assert set(expected["unknown_or_foreign"]) == set(steps[1:])


def test_confirmations_use_only_one_idle_reader_and_keep_checks_per_message():
    data, expected = case("response_completion")
    calls = data["confirmed"]
    want = expected["confirmed"]
    assert calls["kinds"] == ["fit", "forecast", "grade"]
    assert calls["operations"] == ["lookup", "resume", "trace"]
    pairs = [(op, kind) for op in calls["operations"] for kind in calls["kinds"]]
    assert len(pairs) == want["confirmations"] == want["grants"]
    # A held reader occupies the single slot. The other caller still gets service.
    first = calls["readers"][0]
    assert want["idle_limit"] == 1
    assert want["connect"] == [
        int(index == 0 or who != first) for index, who in enumerate(calls["readers"])
    ]
    assert want["operator"] == "served" and want["retries"] == 0
    assert want["interrupted"] == expected["reads"]


def test_recording_prefix_preserves_command_and_deadline_denominators():
    data, want = case("ready_dispatch")
    actions, target = case(data["basis"])
    loads, _ = case("strategy_load")
    assert data["sinks"] == actions["sinks"]
    assert list(data["paths"]) == list(actions["paths"])
    assert [data["sync"], data["control"]] == actions["sync"]
    assert set(data["paths"]) == set(want["events"]) == set(want["commits"])
    for path, count in want["events"].items():
        assert 0 < want["commits"][path] <= count
    assert sum(len(target[k]["commands"]) for k in data["paths"]) == want["commands_per_sink"]
    assert sum(want["required_per_sink"].values()) == 11
    assert 11 + want["required_per_sink"]["replace"] == want["commands_per_sink"]
    assert target["justified_hedge_blocks_per_sink"] == (
        actions["runs_per_cell"] * want["blocked_hedges_per_sink"]
    )
    for action in want["required_per_sink"]:
        assert loads["internal_us"][action] == (8000 if action == "replace" else 5000)
    for offered, n in zip(data["ready"], want["taken"], strict=True):
        assert 1 <= n <= min(3, len(offered))
        assert "send" not in offered[: n - 1]
        if n > 1:
            assert offered[:n] in (
                ["quote", "reserve"], ["quote", "send"], ["reserve", "send"],
                ["quote", "reserve", "send"],
            )
    assert len(data["cuts"]) == len(want["new_entries"]) == len(want["retry_bytes"])
    for rows, grant, reserved in zip(
        want["new_entries"], want["retry_bytes"], want["reserved"], strict=True
    ):
        assert grant == (rows == 0) == (reserved == 0)
        if rows:
            assert rows == len(data["account"]) and reserved == actions["initial"][2]


def test_public_snapshot_limits_and_expiry():
    from decimal import Decimal

    sample, expected = case("market_receiver")
    symbols = sorted(set(sample["symbols"]))
    assert len(symbols) == expected["logical_inputs"]
    assert expected["groups"] == [symbols[i::2] for i in range(2)]
    assert expected["automatic_groups"] == [symbols]
    assert sample["connections"] * len(expected["groups"]) == expected["requested"]
    assert len(sample["events"]) == len(expected["active"]) == len(expected["observable"])
    assert len(sample["rejections"]) == len(expected["rejections"])
    first, duplicate, fresh = sample["quotes"]
    for field in ("b", "B", "a", "A"):
        assert Decimal(first[field]) == Decimal(duplicate[field])
    assert expected["selected"] == [first["u"], fresh["u"]]
    assert expected["expires_us"] == [t + sample["ttl_us"] for t in sample["received_us"][::2]]
    for quote, result in zip((first, fresh), expected["decisions"], strict=True):
        bid, ask = Decimal(quote["b"]), Decimal(quote["a"])
        assert (ask - bid) * 10000 >= 0
        assert ((ask - bid) * 10000 >= bid * sample["minimum_bps"]) == (result == "wide")
    assert sample["read_at_us"][1::2] == expected["expires_us"]
    assert expected["read_at"][1::2] == ["expired", "expired"]


def test_market_history_stops_at_the_first_read_and_counts_observed_omissions() -> None:
    sample, expected = case("market_receiver")
    given, result = sample["history"], expected["history"]
    skipped = given["skipped"]
    assert result["hold"] == {
        "reason": "queue_overflow", "from": min(skipped), "through": max(skipped),
        "skipped": len(skipped),
    }
    assert given["before"] < min(skipped) <= max(skipped) < result["representative"]
    assert result["representative"] == given["fresh"]
    assert result["applied"] == [given["before"], given["fresh"]]
    assert result["next_read"] == result["applied"] + [given["after_page_one"]]
    assert result["kinds"] == ["pick", "apply", "hold", "pick", "apply"]
    assert result["through"] == len(result["kinds"])
    assert all(1 <= len(page) <= given["limit"] for page in result["pages"])
    assert sum(result["pages"], []) == list(range(1, result["through"] + 1))
