"""Derive the edited outputs from recorded inputs, without using either SDK."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"
CASE = json.loads((ROOT / "event_outputs.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
EVENTS = json.loads((ROOT / DATA["events"]).read_bytes())["input"]
SAMPLE = json.loads((ROOT / EVENTS["source"]).read_bytes())["input"]


def difference(original, edited):
    return next(i for i, (a, b) in enumerate(zip(original, edited, strict=True), 1) if a != b)


def test_close_uses_the_prior_target_on_an_unmodified_revision():
    edit, expected = DATA["target"], WANT["target"]
    original = SAMPLE["definitions"][edit["form"]]["decision"]
    assert expected["ports"] == ["X.close"]
    assert expected["rule"] == [
        "choose",
        ["ge@1", ["read", "X.close"], ["ticks", edit["limit"]]],
        ["lots", edit["cap"]],
        "$original",
    ]

    def replay(with_quote, change):
        seen = set()
        if with_quote:
            yield "no_trigger"
        for index, (end, revision, final, close) in enumerate(SAMPLE["bar"]["events"]):
            if with_quote and index == EVENTS["target_order"]["through_bar"]:
                break
            if not final:
                yield "unconfirmed"
            elif (end, revision) in seen:
                yield "duplicate"
            else:
                seen.add((end, revision))
                if with_quote and end == 0 and revision == 1:
                    close = edit["first_close"]
                old = original["lots"] if close >= original["threshold"] else 0
                yield edit["cap"] if change and close >= edit["limit"] else old

    plain, quoted = (list(replay(q, True)) for q in (False, True))
    assert (plain, quoted) == (expected["bar"], expected["with_quote"])
    assert [
        difference(replay(False, False), plain),
        difference(replay(True, False), quoted),
    ] == expected["first_difference"]
    context = EVENTS["target_order"]
    market, _, _, bid, _ = context["quote"]
    [(send, goal), (cancel, zero)] = [(i, x) for i, x in enumerate(quoted, 1) if type(x) is int]
    needed = goal - context["inventory"]
    assert zero == 0 and needed == expected["reserved_after_cancel"] > 0
    assert expected["commands"] == [
        [send, ["O8", "new", market, bid, needed]],
        [cancel, ["C9", "cancel", "O8"]],
    ]
    assert WANT["stop_after"]["target"] == send


def test_alignment_on_both_sides_and_unchanged_working_bid():
    edit, expected = DATA["pair"], WANT["pair"]
    primary, peer = edit["markets"]
    tape = SAMPLE["cross"]
    forward, reverse = tape["orders"]
    old = edit["prior"]
    bid = ["partial_bid", "buy", ["read", primary + ".bid"], ["lots", 1]]
    assert old == [
        "choose",
        [
            "ge@1",
            ["subtractTicks@1", ["read", peer + ".ask"], ["read", primary + ".bid"]],
            ["ticks", 4],
        ],
        bid,
        ["unchanged"],
    ]
    assert expected["rule"] == [
        "choose",
        [
            "ge@1",
            ["subtractTicks@1", ["read", primary + ".ask"], ["read", peer + ".ask"]],
            ["ticks", edit["override_at"]],
        ],
        bid,
        "$original",
    ]
    assert expected["original_ports"] == ["X.bid", "Y.ask"]
    assert expected["ports"] == ["X.ask", *expected["original_ports"]]

    seed = [list(x) for x in tape["seed"]]
    assert seed[0][0] == primary
    seed[0][3] = edit["initial_bid"]

    def replay(order, ttl, change):
        latest = {}
        for market, _, t, bid, ask in [
            *seed,
            *(tape["updates"][n] for n in order),
            *edit["tail"],
        ]:
            latest[market] = t, bid, ask
            if len(latest) < 2 or any(t - point[0] >= ttl for point in latest.values()):
                yield "unavailable"
                continue
            _, x_bid, x_ask = latest[primary]
            y_ask = latest[peer][2]
            override = change and x_ask - y_ask >= edit["override_at"]
            yield "bid" if override or y_ask - x_bid >= 4 else "unchanged"

    original = list(replay(forward, edit["ttl_ms"], False))
    changed = list(replay(forward, edit["replace_ttl_ms"], True))
    short = list(replay(forward, edit["boundary_ms"], True))
    reversed_rows = list(replay(reverse, edit["replace_ttl_ms"], True))
    assert reversed_rows == expected["reordered"]
    assert difference(changed, reversed_rows) == expected["first_difference"]
    assert original == expected["original"] and changed == expected["edited"]
    assert short == expected["boundary"]
    assert (
        difference(original, changed) == expected["first_difference"] == WANT["stop_after"]["pair"]
    )
    # A repeated bid has identical price and size. Neither hold clears the outstanding order.
    (price,) = {p[3] for p in [*tape["updates"], *edit["tail"]] if p[0] == primary}
    for seq, key in [
        (changed, "commands"),
        (short, "boundary_commands"),
        (reversed_rows, "reordered_commands"),
    ]:
        assert expected[key] == [[seq.index("bid") + 1, ["O8", "new", primary, price, 1]]]
        assert [seq[n - 1] for n in expected["held_rows"]] == ["unchanged", "unavailable"]


def test_reconnecting_does_not_grant_another_output_family():
    errors = {case: (code, site) for case, code, site in WANT["invalid"]}
    assert len(errors) == len(WANT["invalid"]) == 12
    for site, family, other in [("target", "target", "pair"), ("buy", "pair", "target")]:
        for name in ("managed", other):
            assert errors[f"{name}_as_{family}"] == ("invalid_port", site)
    assert errors["no_peer"] == ("unsupported_alignment", "markets")
    assert errors["no_close"] == ("missing_port", "X.close")
    assert errors["foreign_quote"] == ("invalid_port", DATA["rename"][0] + ".ask")
    assert errors["foreign_bar"] == ("invalid_port", DATA["rename"][0] + ".close")
    assert errors["negative"] == ("invalid_size", "target")
    assert errors["zero_ttl"] == ("invalid_size", "ttl_ms")
    assert errors["ticks_in_target"] == ("type_mismatch", "target")
    assert errors["full_in_partial"] == ("type_mismatch", "buy")
