"""Cross-check campaign selection, notional changes and scope at the recording kernel."""

import pytest
from qmtl_runtime.campaign_book import scope
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure

from scripts.market_cases import DATA, WANT, message, sample


@pytest.fixture
def kernel(kernel_path):
    with Kernel(kernel_path) as client:
        yield client


def test_cross_cut_keeps_first_alignment_and_only_primary_marks(kernel):
    data = sample()
    cut = kernel("campaignPrepare", **data)
    assert not cut["missing"] and not cut["history"] and not cut["supplemented"]
    report = kernel("campaignAssess", **data)
    assert report["outcome"] == WANT["outcome"]
    assert report["first_difference"] == WANT["first_difference"]
    simulation = report["simulation"]
    rows = simulation["rows"]
    assert simulation["preparation"] == WANT["preparation"]
    assert simulation["first"] == WANT["first"][1]
    assert kernel("campaignFirst", **data)["rows"] == rows[: WANT["first"][2]]
    assert simulation["quotes"] == WANT["quotes"]
    assert simulation["inventory"] == WANT["inventory"]
    assert simulation["peak"] == WANT["peak"]
    assert simulation["postings"] == WANT["postings"]
    assert rows[-1]["positions"] == WANT["last"]
    assert [r["command"] for r in rows if r["command"]] == WANT["orders"]
    assert [r["intent"] for r in rows] == WANT["intents"]
    for mode in ("reference", "incremental"):
        assert (
            rows
            == kernel(
                "strategyReplay",
                evaluation=mode,
                strategy=data["strategy"],
                recording=data["recording"],
            )["rows"]
        )


@pytest.mark.parametrize(
    "change", ["missing_peer", "short", "stale", "expired_first", "wrong_order", "changed_time"]
)
def test_alignment_refusals_and_source_integrity(kernel, change):
    data = sample()
    events = data["recording"]["events"]
    match change:
        case "missing_peer":
            events[:] = [r for r in events if r["type"] == "quote" and r["market"] == "X"]
        case "short":
            del events[2:]
        case "stale":
            events.append(message(DATA["stale"]))
        case "expired_first":
            # Three valid judgments follow the *first* cut at which both markets are known.
            events[:] = [
                events[0],
                message(["Y", 1, 100, 10, 13]),
                message(["X", 42, 101, 4, 9]),
                message(["Y", 2, 102, 10, 13]),
                message(["X", 43, 103, 4, 9]),
            ]
        case "wrong_order":
            events[5]["market"] = "Y"
        case "changed_time":
            events[4]["at"][0] = events[4]["at"][1]
    if change in ("wrong_order", "changed_time"):
        with pytest.raises(
            Failure, match="wrong_scope" if change == "wrong_order" else WANT[change]
        ):
            kernel("campaignAssess", **data)
    else:
        result = kernel("campaignAssess", **data)
        assert result["outcome"] == WANT.get(change, "evaluation_failed")
        assert result["simulation"]["preparation"] == (
            [1, 2, 3] if change == "missing_peer" else [1]
        )


def test_amend_preserves_reserved_size_and_order_identity(kernel):
    cash, n, price, unit, exact, above = DATA["amend_cash"]

    def book(events, domain="recording"):
        return kernel(
            "book",
            scope=scope("joint"),
            cash=cash,
            capacity=n,
            opening=[],
            events=events,
            domain=domain,
        )["ledger"]

    reserve = ["reserve", "R1", "buy", [["A", n]], price, unit]
    amend = ["amend", "M2", "R1", exact]
    full = [reserve, amend]
    old, new, refused = WANT["amend_available"]
    assert book([reserve])["cash_available"] == old
    applied = book(full)
    assert applied["cash_available"] == new and applied["outstanding"] == {"R1": n}
    assert book(full + full) == applied
    for event, code in [
        ([*amend[:-1], above], refused),
        (["amend", "M2", "orphan", 1], "invalid_order"),
        ([*amend[:-1], 0], "invalid_reservation"),
    ]:
        with pytest.raises(Failure, match=code):
            book([reserve, event])
    with pytest.raises(Failure, match="wrong_domain"):
        book([amend], domain="statement")
    first = ["fill", "F1", "R1", 1, price, unit]
    update = [reserve, first, ["settle", "P1", "F1"], amend]
    assert book(update)["cash_available"] == cash - price - exact - 2 * unit
    filled = [*update, ["fill", "F2", "R1", 1, exact, unit], ["settle", "P2", "F2"]]
    assert book(filled)["outstanding"] == {}
    with pytest.raises(Failure, match="invalid_order"):
        book([*filled, ["amend", "M3", "R1", price]])


@pytest.mark.parametrize("initial", [1, 8, 32, 62, 64])
def test_timed_cut_ends_at_first_valid_judgment_and_keeps_each_preparation_row(kernel, initial):
    data = sample()
    events = [message(["X", 41 + i, i, 4, 9]) for i in range(initial)]
    events.extend(message(["Y", 501 + i - initial, i, 100, 103]) for i in range(initial, 64))
    data["recording"]["events"] = events
    prefix = kernel("campaignFirst", **data)["rows"]
    full = kernel("campaignAssess", **data)["simulation"]
    assert full["preparation"] == list(range(1, initial + 1))
    assert prefix == ([] if initial == 64 else full["rows"][: initial + 1])
    assert full["quotes"] == 64 - initial
    if prefix:
        assert prefix[-1]["event"]["seq"] == 501
        assert prefix[-1]["command"] == WANT["orders"][0]


def test_timed_cut_excludes_stale_pairs_and_ends_before_a_later_fault(kernel):
    data = sample()
    data["recording"]["events"] = [
        message(["X", 41, 0, 4, 9]),
        message(["Y", 501, 100, 100, 103]),
        message(["X", 42, 101, 5, 10]),
        message(["Y", 503, 102, 100, 103]),
    ]
    prefix = kernel("campaignFirst", **data)["rows"]
    assert [r["intent"] for r in prefix] == ["unavailable", "unavailable", "bid"]
    with pytest.raises(Failure, match="gap"):
        kernel("campaignAssess", **data)
