"""Recompute role-dependent reads and the first bid from fixture inputs alone."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"


def fixture(filename):
    return json.loads((ROOT / filename).read_bytes())


CASE = fixture("market_roles.json")
DATA, WANT = CASE["input"], CASE["expected"]
EDITS = fixture(DATA["event_edits"])
EVENTS = fixture(EDITS["input"]["events"])["input"]
AMOUNT = fixture(DATA["amount"])


def test_market_roles_and_read_names_are_distinct():
    other = fixture(DATA["other_forms"])["input"]["examples"]
    sources = {
        "target": ["X.close"],
        "pair": ["X.bid", "X.ask", "Y.ask"],
        "amount": [p[0] for p in AMOUNT["input"]["declaration"]["ports"]],
        **{name: [p[0] for p in other[name]["ports"]] for name in ("mixed", "handler")},
        **{name: [p[0] for p in DATA[name]["ports"]] for name in ("names", "aligned")},
    }
    assert sources.keys() == DATA["roles"].keys() == WANT["ports"].keys()
    for name, keys in sources.items():
        old = ["X", "Y"] if name in ("pair", "aligned") else ["X"]
        mapping = dict(zip(old, DATA["roles"][name], strict=True))
        assert len(set(mapping.values())) == len(old)
        expected = [mapping[key[0]] + key[1:] for key in keys]
        assert sorted(expected) == WANT["ports"][name]
    decision = DATA["names"]["decision"]
    assert decision["updates"][0][0] == decision["reset_on_expiry"][0] == "X"
    assert decision["updates"][1] == ["read", False, ["previous", "X"]]
    assert DATA["roles"]["names"] == [decision["slot"]]


def test_renaming_orders_preserves_cancels_quantities_and_positions():
    for name in ("target", "pair", "amount"):
        prior = AMOUNT["expected"] if name == "amount" else EDITS["expected"][name]
        primary = DATA["roles"][name][0]
        expected = []
        for row, command in prior["commands"]:
            oid, action, *args = command
            if action == "new":
                assert args[0] == "X"
                args[0] = primary
            expected.append([row, [oid, action, *args]])
        assert WANT["commands"][name] == expected


def test_only_role_swap_makes_the_peer_have_an_eligible_bid_one_event_earlier():
    cross = fixture(EVENTS["source"])["input"]["cross"]
    edit = EDITS["input"]["pair"]
    primary, peer = DATA["roles"]["pair"]
    assert [peer, primary] == edit["markets"]
    seed = [list(x) for x in cross["seed"]]
    seed[0][3] = edit["initial_bid"]
    seen, orders, rows = {}, [], []
    for market, _, time, bid, ask in [
        *seed,
        *(cross["updates"][i] for i in cross["orders"][0]),
        *edit["tail"],
    ]:
        seen[market] = time, bid, ask
        if len(seen) != 2 or any(time - q[0] >= edit["replace_ttl_ms"] for q in seen.values()):
            rows.append("unavailable")
            continue
        _, price, own_ask = seen[primary]
        peer_ask = seen[peer][2]
        if own_ask - peer_ask >= edit["override_at"] or peer_ask - price >= 4:
            rows.append("bid")
            if not orders:
                orders.append([len(rows), ["O8", "new", primary, price, 1]])
            assert orders[0][1][3] == price
        else:
            rows.append("unchanged")
    before = EDITS["expected"]["pair"]["edited"]
    first = next(i for i, (a, b) in enumerate(zip(before, rows, strict=True), 1) if a != b)
    assert first == before.index("bid") == rows.index("bid") + 1
    assert WANT["swapped"] == dict(rows=rows, first_change=first, commands=orders)


def test_first_invalid_market_or_noncausal_read():
    for (name, primary, peer), (code, at) in zip(DATA["invalid"], WANT["rejections"], strict=True):
        if (peer is None) != (len(DATA["roles"][name]) == 1) or primary == peer:
            assert [code, at] == ["unsupported_alignment", "markets"]
        elif "label" in (primary, peer):
            site = {
                "target": "compare.lhs",
                "names": "compare.lhs",
                "pair": "subtract.rhs" if peer == "label" else "subtract.lhs",
                "amount": "subtract.lhs",
                "mixed": "range.bars",
                "handler": "range.bars",
            }[name]
            assert [code, at] == ["noncausal_input", site]
        else:
            assert any(x in ("", "A.B", "X Y") for x in (primary, peer))
            assert [code, at] == ["invalid_input", None]
