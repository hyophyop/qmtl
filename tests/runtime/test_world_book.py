"""Independent portfolio cuts and failure paths for the native world ledger."""

from itertools import product

import pytest

from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import case


@pytest.fixture
def book(kernel_path):
    with Kernel(kernel_path) as kernel:

        def execute(events=None, *, domain="recording", opening=None, **params):
            source, _ = case("world_book")
            base = {k: source[k] for k in ("scope", "cash", "capacity")}
            return kernel(
                "book",
                domain=domain,
                opening=opening or [],
                events=source["events"] if events is None else events,
                **{**base, **params},
            )

        yield execute


def test_receipts_are_not_inventory_and_settlement_does_not_post_twice(book):
    source, want = case("world_book")
    result = book()
    assert result["rows"] == want["rows"]
    state = result["ledger"]
    for key in ("by_owner", "world", "nav"):
        assert state[key] == want[key]
    assert state["book"] == want["rows"][-1]
    assert state["reconciled"] and state["audit_count"] == 10 and not result["trade"]
    assert state["cash_available"] == 106300
    for n in range(1, len(source["events"]) + 1):
        part = source["events"][:n]
        assert book(part)["ledger"] == book(part + part)["ledger"]
    assert book(source["events"][:3])["ledger"]["cash_available"] == 110000 - 12 * 1010
    assert book(source["events"][:8])["ledger"]["cash_available"] == 103940


def test_statement_mismatch_then_correction_remains_quarantined(book):
    source, want = case("world_book")
    activity = source["events"] + source["unassigned"]
    result = book(activity, domain="statement")
    ledger = result["ledger"]
    assert [r["delta"] for r in ledger["differences"]] == want["differences"]
    assert [r["id"] for r in ledger["differences"]] == ["E1", "E2"]
    assert ledger["by_owner"]["unassigned"][0] == want["unassigned_lots"]
    assert ledger["outstanding"] == {"U0": want["unassigned_outstanding"]}
    fixed = want["corrected"]
    assert ledger["book"][:2] == [fixed["cash"], fixed["inventory"]]
    assert ledger["book"][5:7] == [fixed["payable"], fixed["fees"]]
    assert ledger["world"][-1] == fixed["net"]
    assert not ledger["can_reserve"] and ledger["reconciled"] is False
    assert ledger["audit_count"] == 15 and result["rows"][12] == result["rows"][13]
    assert book(activity, domain="statement") == result
    with pytest.raises(Failure, match="wrong_domain"):
        book(activity)
    with pytest.raises(Failure, match="unreconciled"):
        book(activity + [["reserve", "O3", "buy", [["B", 1]], 1000, 0]], domain="statement")


def test_fifo_opening_lots_and_cash_coverage(book):
    events = [
        ["reserve", "U", "buy", [["A", 2]], 101, 1],
        ["fill", "F", "U", 2, 100, 2],
        ["settle", "S", "F"],
        ["reserve", "V", "sell", [["A", 2]], 120, 1],
        ["fill", "G", "V", 2, 120, 2],
        ["settle", "T", "G"],
        ["mark", "M", 110],
    ]
    one = dict(opening=[["A", 1, 80]], capacity=3, cash=204)
    result = book(events, **one)["ledger"]
    assert result["world"] == [1, 36, 60, 10, 4, 66]
    assert result["nav"] == 350
    assert book(events[:1], **one)["ledger"]["cash_available"] == 0
    with pytest.raises(Failure, match="insufficient_cash"):
        book(events[:1], **{**one, "cash": 203})
    with pytest.raises(Failure, match="insufficient_inventory"):
        book(events[:4] + [["reserve", "V2", "sell", [["A", 2]], 120, 1]], **one)
    with pytest.raises(Failure, match="insufficient_limit"):
        book(events[:1], **{**one, "capacity": 2})


def test_fix_only_last_unsettled_trade_and_no_silent_overfill(book):
    prefix = [["reserve", "O", "buy", [["A", 3]], 1000, 10], ["fill", "F", "O", 3, 1000, 30]]
    fix = ["correct", "J", "F", "desk", "ticket", 2, 990, 20]
    control = book(prefix + [fix, ["mark", "M", 1000]], domain="statement")["ledger"]
    assert control["world"] == [2, -2000, 0, 20, 20, 0]
    assert control["outstanding"] == {"O": 1}
    with pytest.raises(Failure, match="correction_requires_reconciliation"):
        book(prefix + [["settle", "S", "F"], fix], domain="statement")
    excess = [prefix[0], ["fill", "F", "O", 5, 1000, 50], ["mark", "M", 1000]]
    with pytest.raises(Failure, match="unallocated"):
        book(excess)
    state = book(excess, domain="statement")["ledger"]
    assert state["by_owner"]["A"][0] == 3 and state["by_owner"]["unassigned"][0] == 2
    assert state["world"] == [5, -5050, 0, 0, 50, -50]
    assert not state["can_reserve"]
    assert not book(prefix)["ledger"]["reconciled"]


def test_split_quantities_and_costs_do_not_change_the_statement(book):
    data, _ = case("world_book")
    before, after = data["events"][:2], data["events"][6:]
    control = book()["ledger"]
    for cuts in product((0, 1), repeat=5):
        points = [0, *[i for i, cut in enumerate(cuts, 1) if cut], 6]
        sizes = [b - a for a, b in zip(points, points[1:])]
        notices = [["fill", f"F1_{i}", "O1", n, 1000, n * 10] for i, n in enumerate(sizes)]
        settlements = [["settle", f"S1_{i}", row[1]] for i, row in enumerate(notices)]
        result = book([*before, *notices, *notices, ["cancel", "C1", "O1", 6], *settlements, *after])[
            "ledger"
        ]
        assert {**result, "audit_count": control["audit_count"]} == control


def test_invalid_scope_retries_and_ambiguous_units(book):
    data, _ = case("world_book")
    for key, other in [
        ("currency", "EUR"),
        ("lot", 2),
        ("schema", 3),
        ("scale", 1),
        ("rule", 0),
        ("round", "half_up"),
    ]:
        with pytest.raises(Failure, match="incompatible_schema"):
            book(scope={**data["scope"], key: other})
    for event, reason in [
        (["fill", "F1", "O1", 1, 1000, 10], "request_conflict"),
        (["fill", "F3", "O1", 1, 1000, 11], "invalid_fill"),
        (["cancel", "C", "O1", 5], "unreconciled"),
        (["settle", "S", "missing"], "unknown_fill"),
        (["transfer", "T", -110000], "insufficient_cash"),
        (["reserve", "O2", "buy", [["unassigned", 1]], 100, 1], "invalid_reservation"),
    ]:
        with pytest.raises(Failure, match=reason):
            book([*data["events"][:3], event])


def test_unlinked_external_short_cannot_retire_a_reserved_sale(book):
    start = dict(domain="statement", opening=[["A", 1, 1000]])
    orphan = ["orphan", "U", "sell", 1, 1100, 5]
    before = [["reserve", "O", "sell", [["A", 1]], 1100, 5], orphan, orphan]
    pending = book(before, **start)["ledger"]
    assert pending["outstanding"] == {"O": 1} and pending["valuation"] == "missing_mark"
    assert pending["book"] == [100000, 0, 0, 1, 1095, 0, 5, 0]
    result = book(before + [["mark", "V", 1050]], **start)["ledger"]
    assert result["by_owner"]["unassigned"] == [-1, 1095, 0, 50, 5, 45]
    assert result["world"][-1] == 95
    assert not result["reconciled"]
    with pytest.raises(Failure, match="wrong_domain"):
        book([orphan])


def test_atomic_offset_has_two_sides_and_only_external_remainder(book):
    data, expected = case("world_book")
    pair, want = data["opposite"], expected["offset"]
    price = pair["price"]
    a, b = pair["requests"]
    n = pair["external_fill"]
    init = dict(opening=[[owner, q, price] for owner, q in zip("AB", pair["inventory"])])
    quote = ["offset", "N", ["A", a, "a1"], ["B", -b, "b1"], price, pair["fee"] // n]
    inside = book([quote, ["mark", "M", price]], **init)["ledger"]
    assert [inside["by_owner"][name][0] - pair["inventory"][k] for k, name in enumerate("AB")] == want[
        "internal"
    ]
    assert [inside["by_owner"][name][1] for name in "AB"] == want["cash_transfer"]
    assert inside["outstanding"] == {"N": want["outside_order"]}
    traded = [quote, ["fill", "F", "N", n, price, pair["fee"]], ["mark", "M", price]]
    result = book(traded + traded, **init)["ledger"]
    assert result["world"][1] == want["net_cash"]
    assert result["outstanding"] == {"N": want["remaining"]}
    assert [result["by_owner"][name][0] for name in "AB"] == want["ending_lots"]
    for idx in (2, 3):
        denied = [*quote]
        denied[idx] = [*quote[idx][:2], None]
        with pytest.raises(Failure, match="missing_approval"):
            book([denied], **init)
    with pytest.raises(Failure, match="insufficient_cash"):
        book([quote], cash=1, **init)
    with pytest.raises(Failure, match="insufficient_inventory"):
        book([["reserve", "V", "sell", [["B", 1]], 1100, 1], quote], **init)
    with pytest.raises(Failure, match="wrong_domain"):
        book([quote], domain="statement", **init)


def test_fully_matched_import_is_still_a_read_only_statement(book):
    events = [["statement", "S", "bank", 100000, 0, 0, 0, 0]]
    result = book(events, domain="statement")
    assert result["ledger"]["reconciled"] is True
    assert result["ledger"]["can_reserve"] is False
    assert result["trade"] is False


def test_missing_custody_of_one_position_is_not_charged_to_another_slot(kernel_path):
    data, _ = case("world_book")
    with Kernel(kernel_path) as kernel:
        args = {k: data[k] for k in ("scope", "cash", "capacity")}

        def assess(limits):
            return kernel(
                "campaignBook",
                **args,
                domain="recording",
                opening=[["A", 1, 100]],
                events=[["reserve", "P", "buy", [["A", 2]], 100, 0], ["mark", "M", 100]],
                assignments=limits,
            )

        assert assess([["A", 5, False]])["allocation"] == {
            "by_slot": {"A": 5},
            "charged": 5,
            "available": 7,
        }
        assert assess([["A", 5, True]])["allocation"] == {
            "by_slot": {"A": 3},
            "charged": 3,
            "available": 9,
        }
        for assignment in ([], [["A", 2, False]], [["B", 4, False]], [["A", 5, False], ["A", 5, True]]):
            with pytest.raises(Failure, match="outside_approval"):
                assess(assignment)


def test_reversal_preserves_prior_settlement_and_reopens_only_reversed_lots(book):
    data, expected = case("world_book")
    sample = data["repairs"]["reversal"]
    events = sample["events"]
    fix = events[-2]
    prior = events[:4]

    def imported(rows):
        return book(rows, cash=sample["cash"], domain="statement")["ledger"]

    for key, value in expected["repairs"]["reversal"].items():
        assert imported(events)[key] == value
    assert imported(events + [fix]) == imported(events)
    assert imported(events)["valuation"] == events[3][-1]
    for bad in [fix[:-1] + [1], fix[:-2] + [-1, 0], ["fill", "H", "O", 0, 1000, 0]]:
        with pytest.raises(Failure, match="invalid_fill"):
            imported(prior + [bad])
    with pytest.raises(Failure, match="unknown_fill"):
        imported(events + [["settle", "S", "G"]])
    with pytest.raises(Failure, match="correction_requires_reconciliation"):
        imported(events + [["correct", "J2", *fix[2:]]])
    # Only the earlier purchase can settle. The original order still has two open lots.
    result = imported(
        events
        + [
            ["settle", "S", "F"],
            ["cancel", "C", "O", 1],
            ["statement", "R", "exchange", 2025, 1, 10, 0, 0],
        ]
    )
    assert result["reconciled"] and result["book"] == [2025, 1, 0, 0, 0, 0, 10, 0]
    assert result["nav"] == 3035
    external = [["external", "E", "buy", 3, 1000], ["external_fill", "G", "E", 2, 990, 20], fix]
    assert imported(external)["outstanding"] == {"E": 3}
    assert imported(external)["book"] == [3030, 0, 3, 0, 0, 0, 0, 0]


def test_imported_fee_discloses_deficit_until_resolved(book):
    source, expected = case("world_book")
    sample = source["repairs"]["held_fee"]
    ledger = book(domain="statement", **sample)["ledger"]
    assert ledger["cash_available"] == expected["repairs"]["held_fee"]["cash_available"]
    assert not ledger["can_reserve"] and not ledger["reconciled"]
    with pytest.raises(Failure, match="insufficient_cash"):
        book([["reserve", "E", "buy", [["A", 1]], 1000, 0], ["fee", "K", 10]], cash=1000)
    over = [["fee", "K", 1001], ["statement", "R", "exchange", -1, 0, 1001, 0, 0]]
    assert not book(over, domain="statement", cash=1000)["ledger"]["reconciled"]
    funded = over + [["transfer", "D", 11], ["statement", "E", "exchange", 10, 0, 1001, 0, 0]]
    assert book(funded, domain="statement", cash=1000)["ledger"]["reconciled"]


def test_imported_flows_cross_zero_without_changing_profit_or_forgiving_holds(book):
    source, expected = case("world_book")
    for name in ("partial_funding", "withdrawal"):
        sample = source["repairs"][name]
        recorded = book(domain="statement", **sample)["ledger"]
        for key, value in expected["repairs"][name].items():
            assert recorded[key] == value
        assert not recorded["can_reserve"] and not recorded["reconciled"]
        assert recorded["world"][-1] == -recorded["book"][6]
    locked = [["reserve", "H", "buy", [["A", 1]], 1000, 0], ["transfer", "W", -1]]
    with pytest.raises(Failure, match="insufficient_cash"):
        book(locked, cash=1000)
    assert book(locked, domain="statement", cash=1000)["ledger"]["cash_available"] == -1
    for domain in ("recording", "statement"):
        with pytest.raises(Failure, match="insufficient_cash"):
            book([["transfer", "Z", 0]], domain=domain)

    steps = [
        ["fee", "K", 1010],
        ["transfer", "D", 5],
        ["statement", "T", "exchange", -5, 0, 1010, 0, 0],
    ]
    partial = book(steps, domain="statement", cash=1000)["ledger"]
    assert not partial["reconciled"] and partial["cash_available"] == -5
    paid = steps + [["transfer", "D", 5], ["transfer", "D2", 5]]
    assert not book(paid, domain="statement", cash=1000)["ledger"]["reconciled"]
    final = book(
        paid + [["statement", "T2", "exchange", 0, 0, 1010, 0, 0]], domain="statement", cash=1000
    )["ledger"]
    assert final["reconciled"] and final["cash_available"] == 0
    assert final["nav"] == 0 and final["world"][-1] == -1010
    assert final["book"][7] == 10


def test_fixed_order_before_and_after_a_late_notice_matches_each_ledger_cut(book):
    shared, want = case("joint_order")
    ledger, _ = case("world_book")
    reserve = ledger["events"][1]
    assert reserve[3] == shared["orders"]
    first, late = shared["fills"]
    first_fill = ["fill", first[0], "O1", first[1], 1000, first[1] * 10]
    for split in range(late[1] + 1):
        parts = [["fill", f"L{i}", "O1", n, 1000, 10 * n] for i, n in enumerate([split, late[1] - split]) if n]
        events = [reserve, first_fill, *parts, *parts]
        pending = book(events)["ledger"]
        a, b, locked_a, locked_b, _ = want["cancel"][1]
        assert pending["book"][1:3] == [a + b, locked_a + locked_b]
        assert pending["cash_available"] == 100000 - 12 * 1010
        with pytest.raises(Failure, match="unreconciled"):
            book(events + [["cancel", "C", "O1", 6]])
        closed = book(events + [["cancel", "C", "O1", 8], ["mark", "M", 1050]])["ledger"]
        assert closed["cash_available"] == 100000 - 8 * 1010
        assert closed["book"][1:3] == [8, 0]
        for who, qty in [("A", a), ("B", b)]:
            assert closed["by_owner"][who] == [qty, -1010 * qty, 0, 50 * qty, 10 * qty, 40 * qty]
        assert closed["nav"] == 100320


def test_imported_fee_correction_changes_only_the_unassigned_lot(book):
    feed, _ = case("world_book")
    cuts = []
    for pos in [4, 6]:
        history = feed["events"] + feed["unassigned"][:pos]
        ledger = book(history, domain="statement")["ledger"]
        cuts.append(ledger)
        sums = [sum(parts) for parts in zip(*ledger["by_owner"].values(), strict=True)]
        assert sums == ledger["world"]
        assert ledger["nav"] == 110000 + sums[-1]
        assert not ledger["can_reserve"] and not ledger["reconciled"]
        assert ledger["outstanding"] == {"U0": 1}
    prior, fixed = cuts
    for who in ("A", "B", "common"):
        assert prior["by_owner"][who] == fixed["by_owner"][who]
    assert prior["by_owner"]["unassigned"] == [1, -1103, 0, 50, 3, 47]
    assert fixed["by_owner"]["unassigned"] == [1, -1104, 0, 50, 4, 46]
    assert prior["nav"] - fixed["nav"] == 1
