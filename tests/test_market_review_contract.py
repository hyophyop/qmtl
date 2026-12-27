"""Independent ledger and first-consumer arithmetic. No runtime imports."""

import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"


def data(name):
    return json.loads((FIXTURES / f"{name}.json").read_bytes())["input"]


D = data("market_review")
W = json.loads((FIXTURES / "market_review.json").read_bytes())["expected"]
POLICY = data("campaign")
M = data("strategy")["definitions"]["M"]


def test_policy_and_consumers():
    roles = data("strategy_authoring")["review"]
    ready = W["ready"]
    default = data("strategy")["definitions"][POLICY["definition"]]
    assert ready["warmup"] == POLICY["warmup"]
    assert ready["warmup_for"] == default["decision"]["op"] != M["decision"]["op"]
    assert ready["market"] == M["markets"][0] == default["markets"][0]
    assert ready["history"] == 0 and ready["unobserved"] is None
    assert D["strategy"] == roles["strategy"]
    assert D["policy"] == POLICY["policy"]
    ports = W["ports"]
    assert roles["requires"] == [cap for cap, _ in ports]
    assert len(set(path for _, path in ports)) == len(ports)
    complete = set(roles["worlds"]["complete"])
    assert complete == set(roles["requires"])
    assert complete - set(roles["worlds"]["single"]) == {"partial_quotes"}
    assert sum(D["capacity_pair"]) > POLICY["account_limit"] >= max(D["capacity_pair"])
    assert len(D["events"]) <= POLICY["max_observations"]
    assert W["required"] == "unqualified" and W["live_orders"] == 0


def test_alignment_and_deduplication():
    positions, stamps, seen = {}, {}, {}
    left, right = M["markets"]
    rule = M["decision"]
    received, ready, preparation, intents = {}, [], [], []
    for i, (market, seq, t, bid, ask) in enumerate(D["events"], 1):
        key = (market, seq) if type(seq) is int else (market, seq, bid)
        if type(seq) is int:
            received.setdefault(market, []).append(seq)
            source = dict(D["original_times"]).get(i, t)
            if key in seen:
                assert seen[key] == (source, bid, ask) and source < t
                intents.append("duplicate")
                continue
            seen[key] = (source, bid, ask)
            positions[market] = seq
            stamps[market] = t, ask - bid
        else:
            intents.append("duplicate" if key in seen else "no_trigger")
            seen[key] = ask
            continue
        if len(stamps) == 1:
            preparation.append(i)
            intents.append("unavailable")
            continue
        assert all(t - when < rule["ttl_ms"] for when, _ in stamps.values())
        ready.append([market, seq, i])
        difference = stamps[left][1] - stamps[right][1]
        intents.append("bid" if difference >= rule["minimum"] else "unchanged")
    assert W["received"] == [[m, a[0], a[-1], len(a)] for m, a in received.items()]
    assert W["last"] == [[m, positions[m]] for m in M["markets"]]
    assert preparation == W["preparation"] and intents == W["intents"]
    assert ready[0] == W["first"] and len(ready) == W["quotes"] >= POLICY["minimum_observations"]
    assert D["stale"][2] - stamps[right][0] == rule["ttl_ms"]
    a, b, c, d = D["expired_pair"]
    assert a[0] == c[0] == left and b[0] == d[0] == right
    assert b[2] - a[2] == rule["ttl_ms"]
    assert max(c[2] - b[2], d[2] - c[2]) < rule["ttl_ms"]
    assert W["expired_pair"] == dict(
        preparation=[1], hold_row=2, first_valid=[c[0], c[1], 3], input_ready=False
    )
    assert {W[key] for key in ("short", "missing_peer", "stale")} == {"evaluation_failed"}


def test_account_priced_only_in_the_written_market():
    scale, fee = POLICY["unit"], POLICY["fee"]
    cash, lots = POLICY["cash"], D["opening"]
    original = cash + lots * D["events"][0][3] * scale
    orders, fills, fees, commands, peak = {}, set(), 0, [], lots
    for frame, kind, *args in W["postings"]:
        market, seq, _, x, y = D["events"][frame - 1]
        if kind == "mark":
            assert market == M["markets"][0] and args == [x]
            price, source = x * scale, seq
        elif kind == "new":
            order, bid, size = args
            assert W["intents"][frame - 1] == "bid" and order not in orders
            assert bid * scale == price
            orders[order] = (price, size)
            commands.append([order, kind, M["markets"][0], bid, size])
        elif kind == "amend":
            amendment, order, bid = args
            assert bid * scale == price
            orders[order] = (price, orders[order][1])
            commands.append([amendment, kind, order, bid])
        else:
            assert kind == "fill" and args == [x, seq, y] and (seq, x) not in fills
            basis, size = orders.pop(seq)
            assert size == y and market == M["markets"][0]
            cash -= (basis + fee) * size
            fees += fee * size
            lots += size
            fills.add((seq, x))
        reserved = sum(n for _, n in orders.values())
        peak = max(peak, lots + reserved)
        nav = cash + price * lots
        summary = [len(commands), len(fills), reserved, cash, lots, fees, nav - original, nav]
        if len(commands) == 1 and kind == "new":
            assert summary == W["first_record"]
    assert W["account"] == summary and W["orders"] == commands
    assert W["peak"] == peak == D["capacity_pair"][1]
    assert W["final_seq"] == source and W["final_market"] == M["markets"][0]
    assert W["cash_available"] == cash - sum((p + fee) * n for p, n in orders.values())
    initial, count, old, unit, exact, over = D["amend_cash"]
    for p, remaining in zip((old, exact, over), W["amend_available"], strict=True):
        free = initial - count * (p + unit)
        assert remaining == (free if free >= 0 else "insufficient_cash")



def test_first_ready_and_required_writes_are_independent_of_observed_sends():
    assert W["summary"] == dict(
        preparation=W["preparation"], first_valid=W["first"], hold_row=None, input_ready=True
    )
    pattern = D["load"]
    load = data("strategy_load")
    normal, burst, control = (load[k] for k in ("normal", "burst", "control"))
    assert pattern["order"] == ["python", "rust", "rust", "python"]
    assert pattern["sinks"] == ["record", "socket"]
    assert pattern["stall_us"][1] > normal["period_us"] > D["budget_us"]
    assert normal["period_us"] < 1_000 * M["decision"]["ttl_ms"] <= control["period_us"]
    assert pattern["spread"][0] - pattern["spread"][1] == M["decision"]["minimum"]
    assert len(set(pattern["bids"][0])) == len(pattern["bids"][0]) == 2
    assert burst["simultaneous"] > burst["capacity"]
    for name in pattern["paths"]:
        n = (load[name]["length"] if name in ("normal", "control")
             else burst["simultaneous"] + burst["subsequent_normal"])
        # Each available pair requires one initial opening or a price change.
        pairs, remainder = divmod(n, 2)
        assert remainder == 0
        last = [seq + pairs - 1 for seq in pattern["seq"]]
        commands = [n, 0, 0] if name == "control" else [1, 1, pairs - 1]
        assert W["load"][name] == [n, *commands, *last]



def test_confirmed_attribution_requires_a_closed_recording_ledger():
    end = W["closed_at"]
    x = M["markets"][0]
    first, last = [r[3] for r in D["events"][:end] if r[0] == x and type(r[1]) is int]
    fill_price = W["orders"][1][-1]
    assert fill_price == last and W["orders"][1][2] == D["events"][end-2][1]
    assert W["orders"][1][1] == "amend" and W["account"][2] > 0
    unit, fee = POLICY["unit"], POLICY["fee"]
    cash = POLICY["cash"] - fill_price * unit - fee
    inventory = D["opening"] + 1
    nav = cash + inventory * last * unit
    net = nav - (POLICY["cash"] + D["opening"] * first * unit)
    assert W["closed_account"] == [2, 1, 0, cash, inventory, fee, net, nav]
    assert W["attribution"] == dict(
        draft=None, pending=None, reconciled=net, exclusion_estimate=None
    )
