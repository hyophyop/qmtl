"""Arithmetic and identity checks for the design examples, independent of both SDKs."""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "contracts/fixtures"


def example():
    fixture = json.loads(
        (FIXTURES / "strategy_authoring.json").read_text(encoding="utf-8")
    )
    return fixture["input"], fixture["expected"]


def test_template_and_composition_have_the_same_terms():
    data, expected = example()
    source = json.loads((FIXTURES / "strategy.json").read_text(encoding="utf-8"))[
        "input"
    ]
    base = data["base"]
    template = source["definitions"][data["template"].split("#")[1]]
    assert template["markets"] == [base["market"]]
    assert template["triggers"] == base["triggers"]
    decision = template["decision"]
    assert [decision[k] for k in ("minimum", "maximum", "ceiling", "lots")] == [
        base[k] for k in ("minimum_ticks", "maximum_ticks", "ceiling_lots", "size_lots")
    ]
    assert base["window"] == source["history"]["length"]
    variant = data["variants"]["confirmed"]
    graph = expected["confirmed"]
    assert graph["nodes"]["width"][1]["count"] == variant["window"]
    assert graph["state"]["previous"]["initial"] is variant["previous"]
    assert graph["nodes"]["spread"][0] == decision["spread"]
    assert graph["nodes"]["width"][0] == decision["width"]
    assert graph["nodes"]["spread"][1] == {
        name: field.replace("quote.", f"quote.{base['market']}.")
        for name, field, _ in template["ports"]
        if name in {"lhs", "rhs"}
    }


def test_graph_and_request_equivalence_are_different_partitions():
    data, expected = example()
    base = data["defaults"] | data["base"]
    assert data["defaults"]["action"] == "evaluate"
    assert "action" not in data["base"]
    requests = {"base": base, **{k: base | v for k, v in data["variants"].items()}}
    labels = [
        (name, group)
        for group, names in expected["graph_classes"].items()
        for name in names
    ]
    assert len(labels) == len(dict(labels)) == len(requests)
    assert dict(labels).keys() == requests.keys()

    def graph(request):
        return {
            k: v
            for k, v in request.items()
            if k not in {"world", "action", "data", "placement"}
        }

    for left, a in labels:
        for right, b in labels:
            assert (graph(requests[left]) == graph(requests[right])) == (a == b)
    assert [k for k, v in data["variants"].items() if base | v == base] == expected[
        "same_request_as_base"
    ]


def test_window_boundary_and_first_decision_after_restart():
    data, expected = example()
    bars, base = data["history"], data["base"]
    older, peak = bars["older_high"]
    ends = [bars["last_end_ms"] - n * bars["period_ms"] for n in range(bars["count"])]
    short = data["variants"]["short"]["window"]
    assert ends[short - 1 : short + 1] == [data["missing_end_ms"], older]
    widths = {
        name: max(peak if t == older else bars["high_ticks"] for t in ends[:length])
        - bars["low_ticks"]
        for name, length in (("base", base["window"]), ("short", short))
    }
    assert widths == expected["width_ticks"]
    rows = data["quotes"]
    assert all(ends[0] <= t < ends[0] + bars["period_ms"] for _, t, _, _ in rows)
    unique = [i for i, row in enumerate(rows) if row not in rows[:i]]
    assert len({rows[i][0] for i in unique}) == len(unique)

    def passes(i, width):
        _, _, bid, ask = rows[i]
        return (
            ask - bid >= base["minimum_ticks"]
            and width <= base["maximum_ticks"]
            and data["inventory_lots"] + base["size_lots"] <= base["ceiling_lots"]
        )

    def intents(eligible):
        return [
            "duplicate" if i not in unique else "bid" if i in eligible else "empty"
            for i in range(len(rows))
        ]

    for name, width in widths.items():
        assert intents({i for i in unique if passes(i, width)}) == expected[name]
    hits = {i for i in unique if passes(i, widths["short"])}
    pairs = [i for prev, i in zip(unique, unique[1:]) if prev in hits and i in hits]
    assert intents(pairs) == expected["confirmed_results"]
    assert [
        max(j for j in unique if j <= i) in hits for i in range(len(rows))
    ] == expected["previous_after"]
    cut = data["checkpoint_after_rows"]
    assert 0 < cut <= pairs[0] and expected["previous_after"][cut - 1]
    assert rows[cut] == rows[cut - 1]
    assert [
        [rows[i][0], rows[i][2], base["size_lots"]] for i in pairs if i >= cut
    ] == expected["restored_bids"]
    assert expected["missing"] == {
        "result": "unavailable",
        "end_ms": ends[short - 1],
        "previous_after": data["variants"]["confirmed"]["previous"],
        "intents": [],
    }


def test_registered_handler_matches_decisions_without_sharing_graph_identity():
    data, expected = example()
    variant = data["variants"]["handler"]
    assert variant == data["variants"]["confirmed"] | {"handler": "desk.confirm_bid@1"}
    handler = expected["handler"]
    calls = iter(handler["calls"])
    prior = variant["previous"]
    for quote, short, result, state in zip(
        data["quotes"],
        expected["short"],
        expected["confirmed_results"],
        expected["previous_after"],
        strict=True,
    ):
        if short == "duplicate":
            assert result == "duplicate" and state is prior
            continue
        eligible = short == "bid"
        assert next(calls) == [quote[0], prior, eligible, quote[2], state, result]
        assert state is eligible
        assert result == ("bid" if prior and eligible else "empty")
        prior = state
    assert next(calls, None) is None
    assert handler["calls_with_missing_history"] == 0


@pytest.mark.parametrize("name", ["base", "fill", "timer"])
def test_trigger_choice_is_independent_of_expiry(name):
    data, expected = example()
    case = data["trigger_case"]
    spec = data["base"] | data["variants"].get(name, {})
    _, received, bid, ask = case["quote"]
    first, duplicate = case["fill"]["notices_ms"]
    assert received < first < duplicate < case["advance_ms"]
    assert ask - bid >= spec["minimum_ticks"]
    assert (
        data["history"]["high_ticks"] - data["history"]["low_ticks"]
        <= spec["maximum_ticks"]
    )
    after = data["inventory_lots"] + case["fill"]["lots"]
    assert (
        data["inventory_lots"] + spec["size_lots"]
        <= spec["ceiling_lots"]
        < after + spec["size_lots"]
    )
    assert after == expected["trigger_case"]["inventory_lots"]
    fires = "timer" in spec["triggers"]
    if fires:
        assert received + spec["ttl_ms"] == case["advance_ms"]
    assert expected["trigger_case"][name] == [
        "bid",
        "empty" if "fill" in spec["triggers"] else "no_trigger",
        "duplicate",
        "withdraw" if fires else "no_trigger",
    ]


def test_review_requires_market_capabilities():
    data, expected = example()
    review = data["review"]
    for name, available in review["worlds"].items():
        missing = set(review["requires"]) - set(available)
        assert expected["review"][name] == (
            ["unsupported_capability", *sorted(missing)]
            if missing
            else ["eligible_for_review"]
        )


def test_reconnect_preserves_request_scope_and_receipt():
    data, expected = example()
    recovery, result = data["recovery"], expected["recovery"]
    events = list(zip(recovery["events"], result["responses"], strict=True))
    assert events[0][0][0] != events[1][0][0]
    assert events[0][1] == ["outcome_unknown", recovery["id"]]
    assert events[1][1] == ["found", recovery["run"]]
    for (_, action, variant), response in events[2:]:
        if action == "retry":
            original = data["defaults"] | data["base"]
            changed = (original | data["variants"][variant]) != original
            assert response == (
                ["request_conflict"]
                if changed
                else ["original_receipt", recovery["run"]]
            )
        else:
            assert (
                response
                == {
                    "wait_timeout": ["timeout", recovery["run"]],
                    "lookup_revoked": ["read_revoked"],
                }[action]
            )
    assert result["runs"] == 1
    assert (
        result["automatic_resends"]
        == result["withdrawals"]
        == result["live_grants"]
        == 0
    )


def test_registered_half_edge_preserves_negative_rounding():
    data, expected = example()
    operation, result = data["operation"], expected["operation"]
    deltas = [x - y for x, y in operation["spreads_ticks"]]
    edges = result["edge_ticks"]
    assert all(2 * e <= d < 2 * (e + 1) for d, e in zip(deltas, edges, strict=True))
    minimum = operation["minimum_ticks"]
    assert [e >= minimum for e in edges] == result["passes"]
    assert any(d == -1 and e < minimum <= 0 for d, e in zip(deltas, edges, strict=True))


def test_selected_branch_and_required_operands():
    data, expected = example()
    case = data["branch"]
    assert case["missing_ticks"] is None
    assert case["guard"] == [True, False, None]
    assert expected["branch"]["choose"] == [
        case["present_ticks"] if guard is True else "unavailable"
        for guard in case["guard"]
    ]
    assert expected["branch"]["all"] == ["unavailable"] * len(case["guard"])


def test_pending_completion_uses_first_matching_reply_only():
    data, expected = example()
    pending, result = data["pending"], expected["pending"]
    required = pending["required"]
    changed = [
        {i for i, (a, b) in enumerate(zip(row, required, strict=True)) if a != b}
        for row in pending["replies"]
    ]
    first = changed.index(set())
    assert all(len(diff) == 1 for diff in changed[:first])
    assert sorted(i for diff in changed[:first] for i in diff) == list(
        range(len(required))
    )
    assert not changed[first + 1]
    assert first + 1 == result["chosen_row"]
    assert [int(i >= first) for i in range(len(changed))] == result["commits_after"]


def test_invalid_compositions_keep_existing_refusals_and_identify_the_write():
    data, expected = example()
    legacy = json.loads((FIXTURES / "strategy.json").read_text(encoding="utf-8"))
    refusals = {
        tuple(change): code
        for change, code in zip(
            legacy["input"]["variants"], legacy["expected"]["errors"], strict=True
        )
    }
    sources = {
        "add": (("unit", "owned", "ticks"), "add.rhs"),
        "compare": (("input", "lhs", "label.close"), "compare.rhs"),
        "read": (("input", "owned", "other.inventory"), "inventory"),
        "emit": (("operator", "op", "command@1"), "buy"),
        "bind": (("implementation", "filter", "callback"), "edge"),
    }
    for (op, target, value), result in zip(
        data["invalid"], expected["invalid"], strict=True
    ):
        if op in sources:
            change, location = sources[op]
            assert result == [refusals[change], location]
        elif op == "update":
            assert value == f"next.{target}"
            assert result == ["cycle", target]
        else:
            assert (op, value) == ("write_twice", "without_merge")
            assert result == ["conflicting_write", target]
