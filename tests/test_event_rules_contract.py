"""Independent oracle for editing target, partial and observed-input declarations."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"
CASE = json.loads((ROOT / "event_rules.json").read_bytes())
INPUT, EXPECTED = CASE["input"], CASE["expected"]
SAMPLE = json.loads((ROOT / INPUT["source"]).read_bytes())["input"]
TEMPLATES = SAMPLE["definitions"]
EDITS = INPUT["edits"]


def test_expand_templates_without_reordering_market_roles_or_price_ports():
    goal, pair = (INPUT["forms"][key] for key in ("A", "M"))
    left, peer = TEMPLATES["M"]["markets"]
    target, compare = TEMPLATES["A"]["decision"], TEMPLATES["M"]["decision"]
    for key, expanded in INPUT["forms"].items():
        template = TEMPLATES[key]
        assert expanded["ir"] == 3 and template["ir"] == 2
        assert expanded["triggers"] == template["triggers"]
        assert expanded["markets"] == template["markets"]
        assert EXPECTED["canonical"][key] == template["decision"]["op"]
    assert goal["ports"] == [[left + ".close", "bar.close", "ticks"]]
    assert goal["decision"] == {
        "op": "on_close@1",
        "output": [
            "choose",
            ["ge@1", ["read", left + ".close"], ["ticks", target["threshold"]]],
            ["lots", target["lots"]],
            ["lots", 0],
        ],
    }
    assert pair["ports"] == [
        [m + "." + name, "quote." + name, "ticks"] for m in (left, peer) for name in ("ask", "bid")
    ]

    def spread(m):
        return [compare["spread"], ["read", m + ".ask"], ["read", m + ".bid"]]

    difference = [compare["spread"], spread(left), spread(peer)]
    assert pair["decision"] == {
        "op": "on_either@1",
        "slot": "buy",
        "ttl_ms": compare["ttl_ms"],
        "output": [
            "choose",
            ["ge@1", difference, ["ticks", compare["minimum"]]],
            ["partial_bid", "buy", ["read", left + ".bid"], ["lots", compare["lots"]]],
            ["unchanged"],
        ],
    }
    assert EXPECTED["unary_scopes"] == [left + ".target", left + ".buy"]
    assert EXPECTED["history"] == {"A": 0, "M": 0, "registered": SAMPLE["history"]["length"]}
    assert EXPECTED["features"] == ["strategy@3", "strategy-events@1"]


def difference(a, b):
    return next(i for i, (x, y) in enumerate(zip(a, b, strict=True), 1) if x != y)


def test_target_corrections_and_outstanding_quantity():
    want = EXPECTED["A"]
    strategy = TEMPLATES["A"]["decision"]

    def decisions(threshold, otherwise):
        versions = set()
        for end, revision, final, close in SAMPLE["bar"]["events"]:
            if not final:
                yield "unconfirmed"
            elif (end, revision) in versions:
                yield "duplicate"
            else:
                versions.add((end, revision))
                yield strategy["lots"] if close >= threshold else otherwise

    base = list(decisions(strategy["threshold"], 0))
    higher = list(decisions(EDITS["threshold"], 0))
    fallback = list(decisions(strategy["threshold"], EDITS["otherwise_lots"]))
    assert (base, higher, fallback) == (want["base"], want["threshold"], want["otherwise"])
    assert [difference(base, higher), difference(base, fallback)] == want["first_difference"]
    context = INPUT["target_order"]
    goal, revised = [n for n in base[: context["through_bar"]] if isinstance(n, int)]
    need = goal - context["inventory"]
    market, _, _, bid, _ = context["quote"]
    assert 0 < need == want["held_after_cancel"] <= context["capacity"]
    assert revised < context["inventory"] + need
    assert want["commands"] == [["O8", "new", market, bid, need], ["C9", "cancel", "O8"]]
    assert want["review"] == ["unsupported_capability", "review.policy"]


def test_both_trigger_orders_and_exclusive_deadline():
    sample = SAMPLE["cross"]
    want = EXPECTED["M"]
    pair = TEMPLATES["M"]
    x, y = pair["markets"]
    policy = pair["decision"]

    def run(order, minimum, age):
        current = {}
        result = []
        for market, _, t, bid, ask in [
            *sample["seed"],
            *(sample["updates"][n] for n in order),
            sample["late"],
        ]:
            current[market] = t, ask - bid
            if len(current) < 2 or any(t - p[0] >= age for p in current.values()):
                result.append("unavailable")
            else:
                gap = current[x][1] - current[y][1]
                result.append("bid" if gap >= minimum else "unchanged")
        return result

    forward, reverse = sample["orders"]
    limit, age = policy["minimum"], policy["ttl_ms"]
    assert run(forward, limit, age) == want["base"]
    assert run(reverse, limit, age) == want["reverse"]
    assert run(forward, EDITS["minimum"], age) == want["minimum"]
    assert run(forward, limit, EDITS["ttl_ms"]) == want["short"]
    assert want["first_difference"] == [
        difference(want["base"], want[k]) for k in ("minimum", "short")
    ]
    cut = INPUT["review_through"]
    assert want["base"][:cut] == ["unavailable", "unchanged", "bid", "unchanged"]
    assert want["review"] == "candidate"
    assert want["base"][cut:] == ["unavailable"]
    assert want["expired_review"] == "evaluation_failed"
    i = want["base"].index("bid") - len(sample["seed"])
    m, _, _, px, ask = sample["updates"][forward[i]]
    assert m == x and px + EDITS["improve_ticks"] < ask
    assert want["improved_orders"] == [
        ["O8", "new", x, px + EDITS["improve_ticks"], policy["lots"]]
    ]


def test_signal_expires_before_the_equal_time_observation():
    case = INPUT["filter"]
    maker = TEMPLATES[case["declaration"]]["decision"]
    want = EXPECTED["registered"]
    assert case["port"] == ["signal", "observed.signal", "ticks"]
    assert maker["op"] == EXPECTED["canonical"]["registered"]
    before = SAMPLE[case["registration"]]["ticks"]
    after = case["edit"]
    assert before == ["subtract", ["spread"], ["max", ["signal"], ["constant", 0]]]
    assert after == ["subtract", ["spread"], ["min", ["signal"], ["constant", 0]]]
    sample = SAMPLE["replay"]
    spread = sample["ask"] - sample["bid"]
    command_rows = []
    for column, suffix, clamp in (("base", "edge", max), ("changed", "changed_edge", min)):
        intents, edges = [], []
        available = None
        for kind, t, _, *value in INPUT["signal"]:
            edge = None
            if kind == "signal":
                available = value
                action = "no_trigger"
            elif not available or t >= available[1]:
                action = "unavailable"
            else:
                edge = spread - clamp(available[0], 0)
                action = "bid" if edge >= maker["minimum"] else "empty"
            edges.append(edge)
            intents.append(action)
        assert edges == want[suffix] and intents == want[column]
        command_rows.append(intents.index("bid") + 1)
    assert command_rows == want["command_rows"]
    assert difference(want["base"], want["changed"]) == want["first_difference"]
    assert want["commands"] == [[sample["order"], "new", "X", sample["bid"], maker["lots"]]]
    assert INPUT["signal"][-1][1] == INPUT["signal"][-3][-1]


def test_signed_intermediates_and_source_bindings():
    low, high = INPUT["signal_extremes"]
    assert low == -(2**63) and high == 2**63 - 1
    sample = SAMPLE["replay"]
    prices = {"quote.bid": sample["bid"], "quote.ask": sample["ask"]}
    edges = [prices[l] - prices[r] for l, r in INPUT["quote_sources"]]
    assert edges == EXPECTED["registered"]["source_edge"]
    assert [edges[0] - max(n, 0) for n in (low, high)] == EXPECTED["registered"]["boundary_edge"]
    assert INPUT["overflow"] == ["subtract", ["add", ["constant", high], ["signal"]], ["spread"]]
    assert high + 1 > high >= high + 1 - edges[0] >= low
    assert INPUT["max_depth"] == 8
    assert EXPECTED["registered"]["overflow"] == "overflow"
    assert len(dict((k, v) for k, *v in EXPECTED["invalid"])) == len(EXPECTED["invalid"])
    for name, row in INPUT["stop_after"].items():
        assert 0 < row < len(EXPECTED[name]["base"])
    assert EXPECTED["duplicate_attempts"] == EXPECTED["live_orders"] == 0
