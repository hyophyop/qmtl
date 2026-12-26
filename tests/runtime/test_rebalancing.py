"""Fixed-cut allocation with a versioned application and actual order obligations."""

import pytest

from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import case


@pytest.fixture
def run(kernel_path):
    data, _ = case("rebalancing")
    with Kernel(kernel_path) as kernel:

        def replay(**overrides):
            return kernel("rebalance", **{**data, **overrides})

        yield replay


def bind(data):
    return {
        **{k: data[k] for k in ("schema", "cut", "source_revision", "policy")},
        "owners": [x["owner"] for x in data["owners"]],
    }


def test_shared_factor_and_preserved_obligations(run):
    data, want = case("rebalancing")
    a, b = data["owners"]
    for name, params in (
        ("concentrated", {}),
        ("independent", {"correlation_bps": 7499}),
        ("independent", {"owners": [a, {**b, "factor": "rates"}]}),
        ("opposite", {"owners": [a, {**b, "target": -4}]}),
        ("poor_A", {"owners": [{**a, "performance": -2}, b]}),
        ("short_cash", {"liquid": 3000}),
    ):
        result = run(**params)
        assert [result["limits"][i] for i in "AB"] == want["limits"][name]
    result = run()
    assert result["priority"] == want["priority"] and result["reduce_first"] == want["reduce_first"]
    assert result["free"] == 0 and result["cost"] == want["concentrated_cost"] and not result["trade"]
    assert [result["over"][i] for i in "AB"] == want["concentrated_over"]
    assert run(owners=[{**b, "performance": 16}, a])["priority"] == ["A", "B"]
    assert run(owners=[{**a, "volatility": 5}, b])["limits"] == {"A": 1, "B": 4}
    assert run(risk_budget=3)["limits"] == {"A": 1, "B": 1}
    assert run(owners=[a, {**b, "target": -8, "reserved": 2}])["limits"] == {"A": 4, "B": -2}
    assert run(outside_pending=9)["limits"] == {"A": 1, "B": 0}
    assert run(outside_pending=11)["limits"] == {"A": 0, "B": 0}


def test_plan_approval_and_application_are_separate_from_fills_and_cancellation(run):
    data, want = case("rebalancing")
    result = run()["application"]
    assert result["rows"] == want["rows"]
    assert result["stages"] == ["planned", "approved"] + ["applied"] * 4
    assert result["account_versions"] == [11, 11, 12, 12, 14, 15]
    assert result["receipt"] == want["rows"][2]
    assert run(actions=["plan", "approve"])["application"]["receipt"] is None
    # Even a retry after all obligations were resolved returns the original
    # installation cut. It cannot restore the old outstanding order.
    replay = run(actions=data["actions"] + ["retry", "confirm_cancel", "late_fill"])["application"]
    assert replay["receipt"] == result["receipt"] and replay["rows"][-1] == result["rows"][-1]
    assert replay["account_versions"][-1] == 15
    with pytest.raises(Failure, match="missing_approval"):
        run(actions=["plan", "apply"])
    with pytest.raises(Failure, match="version_conflict"):
        run(actions=["plan", "approve", ["fill", "F", 1], "apply"])
    with pytest.raises(Failure, match="recovery_required"):
        run(actions=["plan", "approve", "apply", "cancel", "confirm_cancel"])
    with pytest.raises(Failure, match="conflict"):
        run(actions=[*data["actions"], ["fill", "late", 2]])


def test_denials_bind_policy_custody_units_and_cut(run):
    data, want = case("rebalancing")
    actual = {**bind(data), "allocation_version": 7, "account_version": 11}
    tests = [
        ({"observed": 94}, "stale_input"),
        ({"liquid": None}, "missing_input"),
        ({"observed": 101}, "future_input"),
        ({"current": {**actual, "account_version": 12}}, "version_conflict"),
        ({"plan": {**data["plan"], "target": 7}}, "outside_approval"),
        ({"schema": {**data["schema"], "lot": 100}}, "incompatible_schema"),
        ({"actions": ["plan", "approve", "apply", ["apply", 5]]}, "request_conflict"),
    ]
    assert [reason for _, reason in tests] == want["holds"]
    tests.extend(
        [
            (
                {"approval": {**bind(data), "schema": {**data["schema"], "account": "alt"}}},
                "outside_approval",
            ),
            ({"current": {**actual, "owners": ["B", "A"]}}, "incompatible_schema"),
            ({"current": {**actual, "cut": 99}}, "incompatible_schema"),
            ({"current": {**actual, "source_revision": 7}}, "incompatible_schema"),
            ({"current": {**actual, "allocation_version": 8}}, "version_conflict"),
            (
                {"owners": [data["owners"][0], {**data["owners"][1], "performance": None}]},
                "missing_input",
            ),
            ({"window": [20, 96]}, "future_input"),
            ({"policy": 2}, "incompatible_schema"),
            ({"correlation_bps": 10001}, "invalid_input"),
            ({"desk": True}, "invalid_input"),
        ]
    )
    for params, reason in tests:
        with pytest.raises(Failure, match=reason):
            run(**params)


def test_no_capacity_reappears_on_an_unconfirmed_reduction(run):
    data, _ = case("rebalancing")
    for new_limit in range(7):
        for fill in range(1, 5):
            partial = run(
                plan={**data["plan"], "target": new_limit},
                actions=[
                    "plan",
                    "approve",
                    "apply",
                    "cancel",
                    ["fill", "u", fill],
                    ["fill", "u", fill],
                    ["confirmed", fill],
                ],
            )["application"]["rows"]
            assert partial[2] == partial[3]
            assert partial[4] == partial[5]
            for v, n, used, held, free, over in partial[2:-1]:
                assert (v, n) == (8, new_limit)
                assert used + held == 4
                assert free - over == new_limit - 4 and min(free, over) == 0
            assert partial[-1] == [
                8,
                new_limit,
                fill,
                0,
                max(new_limit - fill, 0),
                max(fill - new_limit, 0),
            ]
