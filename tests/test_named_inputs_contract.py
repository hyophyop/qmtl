"""Derive the named guard and decisions without either SDK or the runtime."""

import json
from pathlib import Path

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "named_inputs.json").read_text())
AUTHOR = json.loads((ROOT / "strategy_authoring.json").read_text())["input"]
PROGRAM = json.loads((ROOT / "composition.json").read_text())["input"]["strategy"]
DATA, WANT = CASE["input"], CASE["expected"]


def test_named_inputs_are_canonical_by_role_not_supplied_order():
    expected = PROGRAM["decision"]["output"][1]
    for reverse in (False, True):
        named = {name: ["read", name] for name, _, _ in PROGRAM["ports"]}
        for name, rule, args, params in DATA["bindings"]:
            assert name not in named
            xs = dict(reversed(args) if reverse else args)
            assert len(xs) == len(args)
            if rule == "rangeTicks@1":
                assert set(xs) == {"bars"} and params == [["count", 30]]
                named[name] = [rule, named[xs["bars"]], params[0][1]]
            else:
                assert set(xs) == {"lhs", "rhs"} and not params
                operands = [xs["lhs"], xs["rhs"]]
                named[name] = [rule, *(named[x] if isinstance(x, str) else x for x in operands)]
        assert named["ok"] == expected


def test_positions_by_role_coverage_and_required_history():
    h = AUTHOR["history"]
    highs = {h["last_end_ms"] - i * h["period_ms"]: h["high_ticks"] for i in range(h["count"])}
    end, value = h["older_high"]
    highs[end] = value
    b = AUTHOR["base"]
    for case in ("signals", "reversed", "long", "confirmed", "gap"):
        window = b["window"] if case == "long" else AUTHOR["variants"]["short"]["window"]
        required = sorted(highs, reverse=True)[:window]
        assert len(required) == window
        ready = case != "gap" or AUTHOR["missing_end_ms"] not in required
        width = max(highs[t] for t in required) - h["low_ticks"]
        previous = False
        seen = set()
        observed = []
        for seq, _, bid, ask in AUTHOR["quotes"]:
            if seq in seen:
                observed.append("duplicate")
                continue
            seen.add(seq)
            if not ready:
                observed.append("unavailable")
                continue
            spread = bid - ask if case == "reversed" else ask - bid
            ok = (
                spread >= b["minimum_ticks"]
                and width <= b["maximum_ticks"]
                and AUTHOR["inventory_lots"] + b["size_lots"] <= b["ceiling_lots"]
            )
            observed.append("bid" if ok and (case != "confirmed" or previous) else "empty")
            previous = ok
        assert observed == WANT[case]
        if case in ("long", "reversed"):
            first = next(
                i
                for i, pair in enumerate(zip(observed, WANT["signals"], strict=True), 1)
                if pair[0] != pair[1]
            )
            assert first == WANT["first_change"][case]


def test_missing_duplicate_and_wrong_bindings_are_distinct():
    units = {name: unit for name, _, unit in PROGRAM["ports"]}
    for (tag, args, params), (why, site) in zip(DATA["invalid"], WANT["invalid"], strict=True):
        kind = tag.split("@")[0]
        required = {"bars", "count"} if kind == "rangeTicks" else {"lhs", "rhs"}
        names = [k for k, _ in args + params]
        if why == "unsupported_operation":
            assert site == tag and tag.endswith("@2")
        elif why == "missing_port":
            assert required.difference(names) == {site}
        elif why == "duplicate_port":
            assert names.count(site) == 2
        elif why == "invalid_port":
            assert set(names) - required == {site}
        elif why == "invalid_size":
            assert site == "count"
            n = dict(params)[site]
            assert type(n) is not int or not 1 <= n <= 512
        else:
            assert why == "type_mismatch"
            prefix, role = site.split(".")
            actual = {k: units[name] for k, name in args}
            expected = {
                "rangeTicks": ("range", "bars"),
                "subtractTicks": ("subtract", "ticks"),
                "and": ("and", "bool"),
                "ge": ("compare", actual.get("lhs")),
                "add": ("add", actual.get("lhs")),
            }[kind]
            assert prefix == expected[0] and actual[role] != expected[1]
