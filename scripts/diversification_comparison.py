"""One fixed decision per policy, then a sealed, non-compounding recording replay."""

from __future__ import annotations

from fractions import Fraction
import json
import os
from pathlib import Path
from statistics import variance

from .dispatch_cases import case


def allocations(kernel, sample, policy):
    """Select the same eligible sleeves without access to any forward quotes."""
    names = policy["owners"]
    tapes = [series for series in sample["series"] if series["owner"] in names]
    reference = policy["priority"]
    owners = []
    for series in tapes:
        returns = [gross - cost for _, _, _, gross, cost in series["periods"]]
        assert sum(returns) == reference["performance"]
        # Policy 1 uses conservative whole-bp volatilities.
        assert (reference["volatility"] - 1) ** 2 < variance(returns) <= reference["volatility"] ** 2
        owners.append(
            dict(
                owner=series["owner"],
                factor=series["owner"],
                target=reference["target"],
                performance=sum(returns),
                volatility=reference["volatility"],
                holding=0,
                reserved=0,
            )
        )
    common = {k: sample[k] for k in ("schema", "cut", "window", "ttl", "source_revision")}
    observed = max(row[2] for history in tapes for row in history["periods"])
    priority = kernel(
        "rebalance",
        **common,
        owners=owners,
        policy=1,
        observed=observed,
        desk=policy["size"],
        outside_pending=0,
        liquid=policy["cash"],
        unit_cost=policy["entry"] + policy["fee_per_leg"],
        cost_per_change=0,
        risk_budget=reference["risk_budget"],
        factor_limit=policy["size"],
        correlation_bps=reference["correlation_bps"],
        high_correlation_bps=7500,
    )
    selected = kernel(
        "diversification",
        **{
            **sample,
            "owners": names,
            "series": tapes,
            **{key: policy[key] for key in ("previous", "caps", "turnover")},
        },
    )
    assert selected["status"] == "optimal" and not selected["trade"] and not priority["trade"]
    return {"priority": [priority["limits"][name] for name in names], "mdp": selected["limits"]}


def fixed_offers(rule, weights, index, row):
    start = rule["start_ms"] + index * rule["step_ms"]
    offers = [
        dict(
            owner=name,
            quota=amount,
            arrival_ms=start + rule["arrival_ms"][i],
            delay_ms=rule["delay_ms"][i],
            quantity=rule["size"],
            buy=rule["entry"],
            mark=row[2 * i],
            exit=row[2 * i + 1],
        )
        for i, (name, amount) in enumerate(zip(rule["owners"], weights, strict=True))
    ]
    late = dict(
        owner=rule["owners"][0],
        arrival_ms=start + rule["late_ms"],
        delay_ms=rule["deadline_ms"] + 1,
        quantity=1,
        buy=rule["entry"],
        exit=row[1],
    )
    return dict(
        money="cent",
        lot=1,
        cash=rule["cash"],
        initial_inventory=0,
        external=0,
        start_ms=start,
        end_ms=start + rule["end_ms"],
        fee_per_lot_per_leg=rule["fee_per_leg"],
        deadline_ms=rule["deadline_ms"],
        drawdown_limit=rule["loss_limit"],
        mark_ms=start + rule["mark_ms"],
        settle_ms=start + rule["settle_ms"],
        offers=offers,
        late=late,
    )


def summarize(history, mode):
    cumulative = peak = loss = fees = 0
    changes = []
    for period in history:
        start, mark, closing = period["nav"][mode]
        for change in (mark - start, closing - start):
            peak = max(peak, cumulative + change)
            loss = max(loss, peak - cumulative - change)
        cumulative += closing - start
        changes.append(Fraction(closing - start))
        fees += period["runs"][mode][2]
    risk = variance(changes)
    return dict(
        pnl=cumulative, fees=fees, max_drawdown=loss, sample_variance=[risk.numerator, risk.denominator]
    )


def compare(kernel):
    spec, known = case("maximum_diversification")
    rule = spec["forward"]
    weights = allocations(kernel, spec["sample"], rule)
    assert weights == known["comparison"]
    sealed, expected = case("diversification_forward")
    assert len(sealed["quotes"]) == rule["periods"] and rule["start_ms"] > spec["sample"]["cut"]
    result = {}
    for name, limits in weights.items():
        history = [
            kernel("contribution", **fixed_offers(rule, limits, i, row))
            for i, row in enumerate(sealed["quotes"])
        ]
        for point in history:
            assert not point["trade"] and point["basis"] == "fixed_offers"
            assert sum(owner[1] for owner in point["by_owner"].values()) == point["runs"]["included"][3]
            for who, (_, posted, idle, reassigned) in point["by_owner"].items():
                assert posted == point["legs"]["included"][who]["pnl"]
                for treatment, delta in (("cash", idle), ("reassign", reassigned)):
                    omitted = point["runs"][f"without_{who}_{treatment}"]
                    assert delta == point["runs"]["included"][3] - omitted[3]
        moved = sum(abs(a - b) for a, b in zip(rule["previous"], limits, strict=True)) // 2
        totals = {key.replace("without_", "omit_"): summarize(history, key) for key in history[0]["runs"]}
        result[name] = dict(weights=limits, initial_turnover=moved, later_turnover=0, **totals)
    assert result == expected, result
    return result


if __name__ == "__main__":
    from qmtl_runtime.kernel import Kernel

    if not __debug__:
        raise RuntimeError("Enable the comparison assertions")
    with Kernel(Path(os.environ["QMTL_KERNEL"])) as transport:
        print(json.dumps(compare(transport), sort_keys=True, indent=2))
