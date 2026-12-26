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
