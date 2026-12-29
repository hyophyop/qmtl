"""Counterfactual fixed offers, observation time and cash contention."""

import pytest

from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import case


@pytest.fixture
def experiment(kernel_path):
    inputs, _ = case("contribution")
    with Kernel(kernel_path) as kernel:

        def run(**changes):
            return kernel("contribution", **{**inputs, **changes})

        yield run


def test_replay_is_not_attribution_or_a_new_allocation(experiment):
    _, want = case("contribution")
    result = experiment()
    assert result["basis"] == "fixed_offers"
    assert result["owners"] == ["A", "B"]
    assert not result["trade"] and not result["automatic_reallocation"]
    assert result["runs"] == want["runs"]
    assert result["by_owner"] == want["by_owner"]
    assert result["by_owner"]["B"] == [720, 720, 720, -280]
    assert result["nav"]["included"] == [6060, 5400, 7280]
    for name, rows in result["legs"].items():
        x, y = rows["A"], rows["B"]
        summary = result["runs"][name]
        assert summary[:4] == [x["filled"], y["filled"], x["fees"] + y["fees"], x["pnl"] + y["pnl"]]
        assert summary[-1] == x["late_estimate"] + y["late_estimate"]
        assert summary[4] == result["nav"][name][-1]


def test_no_future_sale_proceeds_and_no_zero_cost_assumption(experiment):
    for total in [0, 1000, 1009, 1010, 1011, 2019, 2020, 3030, 4039, 4040, 5050, 6059, 6060, 10100]:
        result = experiment(cash=total)
        capacity = total // 1010
        b = min(4, capacity)
        a = min(2, capacity - b)
        row = result["runs"]["included"]
        assert row[:5] == [a, b, (a + b) * 20, 250 * a + 180 * b, total + 250 * a + 180 * b]
        assert row[8] == 10 - a - b
        assert result["runs"]["without_B_cash"][0] == min(capacity, 2)
        assert result["runs"]["without_B_reassign"][0] == min(capacity, 6)
    assert experiment(fee_per_lot_per_leg=0)["runs"]["included"][2:4] == [0, 1340]


def test_endpoint_and_first_breach_intervals(experiment):
    data, _ = case("contribution")
    b, a = data["offers"]
    seq = [{**b, "delay_ms": 5}, {**a, "delay_ms": 6}]
    held = experiment(offers=seq)["runs"]["included"]
    assert held[:4] == [0, 4, 80, 720]
    assert held[7:] == [0, 0, 2, 6 * 250 + 230]
    assert experiment(drawdown_limit=660)["runs"]["included"][6] == 0
    loss = experiment(offers=[{**o, "mark": 1100, "exit": 900} for o in [b, a]])
    assert loss["nav"]["included"] == [6060, 6600, 5340]
    assert loss["runs"]["included"][5:7] == [1260, 100]
    assert experiment(late={**data["late"], "exit": 500})["runs"]["included"][3:5] == [1220, 7280]


def test_omission_binding_and_malformed_tape(experiment):
    data, _ = case("contribution")
    b, a = data["offers"]
    result = experiment(offers=[{**b, "owner": "Gamma"}, a])
    assert result["owners"] == ["A", "Gamma"] and result["by_owner"]["Gamma"][-1] == -280
    for change, why in [
        ({"offers": [a, b]}, "invalid_time"),
        ({"offers": [a, a]}, "invalid_scope"),
        ({"offers": [b, {**a, "mark": 0}]}, "invalid_offer"),
        ({"offers": [b, {**a, "arrival_ms": 99}]}, "invalid_offer"),
        ({"late": {**data["late"], "delay_ms": 5}}, "invalid_time"),
        ({"mark_ms": 201}, "invalid_time"),
        ({"initial_inventory": 1}, "incompatible_schema"),
        ({"external": 1}, "incompatible_schema"),
        ({"lot": 10}, "incompatible_schema"),
        ({"money": "usd"}, "incompatible_schema"),
    ]:
        with pytest.raises(Failure, match=why):
            experiment(**change)


@pytest.mark.parametrize("capital", [1009, 3030, 6060, 10100])
@pytest.mark.parametrize("delay", [5, 6])
@pytest.mark.parametrize("exit_a", [860, 1270])
def test_each_exclusion_has_its_own_cash_curve_and_missed_opportunities(experiment, capital, delay, exit_a):
    # B arrives first. Lots cost 1010 before the mark. Selling a lot of A
    # nets exit_a - 10 and B's exit nets 1190. Late offers never fund entry.
    data, _ = case("contribution")
    b_offer, a_offer = data["offers"]
    result = experiment(cash=capital, offers=[
        b_offer | {"delay_ms": delay}, a_offer | {"exit": exit_a}
    ])
    budget = capital // 1010
    first = min(budget, 4) if delay == 5 else 0
    second = min(budget - first, 2)
    amounts = {
        "included": (second, first),
        "without_A_cash": (0, first),
        "without_B_cash": (min(budget, 2), 0),
        "without_A_reassign": (0, first),
        "without_B_reassign": (min(budget, 6), 0),
    }
    profit = {}
    for name, (a, b) in amounts.items():
        short = []
        late = []
        if "without_A" not in name:
            short.append(6 - a)
            late.append(230)
        if "without_B" not in name:
            if delay > 5:
                late.append(720)
            else:
                short.append(4 - b)
        profit[name] = a * (exit_a - 1020) + 180 * b
        middle = capital - 210 * a - 60 * b
        closing = capital + profit[name]
        drawdowns = (capital - middle, max(0, capital - closing))
        assert result["nav"][name] == [capital, middle, closing]
        assert result["runs"][name] == [
            a, b, 20 * (a + b), profit[name], closing, max(drawdowns),
            100 * sum(d > 600 for d in drawdowns), sum(n > 0 for n in short),
            sum(short), len(late), sum(late),
        ]
    for owner, other, net in [("A", "B", second * (exit_a - 1020)), ("B", "A", first * 180)]:
        assert result["by_owner"][owner] == [
            profit[f"without_{other}_reassign"], net,
            profit["included"] - profit[f"without_{owner}_cash"],
            profit["included"] - profit[f"without_{owner}_reassign"],
        ]


def test_attribution_does_not_create_authority_to_trade(experiment):
    result = experiment()
    legs = result["by_owner"]
    total = result["runs"]["included"][3]
    assert sum(v[1] for v in legs.values()) == total
    assert sum(v[3] for v in legs.values()) == 220 != total
    assert not result["automatic_reallocation"] and not result["trade"]
