"""The physical owner revalidates a proposal without authorizing orders."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.path_cost import Action, Evaluation, Evidence, Window, choose_plan
from qmtl_runtime.path_policy import Capacity, Change, Observed, Pool, Replacement
from qmtl_runtime.transport import Failure

from scripts.placement_trial import controller, trial

case = json.loads(Path("contracts/fixtures/network_paths.json").read_bytes())
data, want = case["input"], case["expected"]
stamp = Observed(5, 3, 100_000, 10_000)
current = dict(plan=5, generation=3, now_us=104_000)
active = frozenset("ABC")
measured = Evidence("market", stamp, True, True, (("misses", 0),))
evaluation = Evaluation("market", (("misses", 0),), 2, 4, 8, 3, 2)
pair = (Window(100, 103, 95), Window(100, 104, 97))


def test_budget_includes_overlap_and_rechecks_preparation():
    row, expected = data["overlap"], want["overlap"]
    pool = Pool(
        frozenset().union(*row["shared_active"]),
        frozenset(row["opening"]),
        frozenset(row["closing"]),
    )
    assert pool.occupied == expected["occupied"]
    proposal = Replacement(
        Observed(5, 3, 100_000, 1000 * row["max_age_ms"]),
        "B",
        row["candidate"],
        3,
        (("slots", 1), ("ip_attempts", 1), ("control", 2)),
    )

    def change(
        pool, limit, age=4, generation=3, ready=False, attempts=2, control=5, readers=active
    ):
        limits = (
            Capacity("slots", limit, pool.occupied, row["reserved_slots"]),
            Capacity("ip_attempts", 6, attempts, 1),
            Capacity("control", 8, control, 1),
        )
        return proposal.decide(
            pool,
            limits,
            plan=5,
            generation=generation,
            now_us=100_000 + 1000 * age,
            subscribed=readers,
            first_valid=frozenset("F") if ready else frozenset(),
        )

    assert [
        change(pool, n, age, 3 if fresh else 4).action == Change.PREPARE
        for n, age, fresh in row["cases"]
    ] == expected["can_prepare"]
    assert change(pool, 7, 10).action == Change.PREPARE
    assert change(pool, 7, attempts=5).reason == "ip_attempts"
    assert change(pool, 7, control=6).reason == "control"
    assert change(pool, 7, readers=frozenset("AB")).reason == "fixed_target"
    opened = replace(pool, opening=pool.opening | {"F"})
    assert change(opened, 7).reason == "waiting_input"
    assert change(opened, 6, ready=True).reason == "slots"
    assert change(opened, 7, 11, ready=True).reason == "stale_evidence"
    assert change(opened, 7, generation=4, ready=True).reason == "stale_evidence"
    assert change(opened, 7, ready=True, attempts=5, control=7).action == Change.SWITCH


def choice(
    *, policy=evaluation, windows=pair, baseline=measured, candidate=measured, applied=False, age=2
):
    return choose_plan(
        policy, windows, baseline=baseline, candidate=candidate, applied=applied, age=age, **current
    )


def test_independent_adoption_cases_and_measurement_cost():
    spec, expected = data["cost"], want["cost"]
    windows = tuple(
        Window(*args) for args in zip(spec["off"], spec["observe"], spec["apply"], strict=True)
    )
    assert windows == pair
    assert [w.overhead for w in windows] == expected["observation_overhead"]
    assert [w.savings for w in windows] == expected["savings_after_overhead"]
    outcomes = []
    for setup, misses, fresh, applied in spec["cases"]:
        policy = replace(
            evaluation,
            setup=setup,
            horizon=spec["horizon"],
            margin=spec["margin"],
            ceilings=(("misses", spec["allowed_misses"]),),
        )
        candidate = replace(
            measured,
            metrics=(("misses", misses),),
            observed=stamp if fresh else replace(stamp, max_age_us=1000),
        )
        outcomes.append(choice(policy=policy, candidate=candidate, applied=applied))
    assert [v.action for v in outcomes] == expected["decision"]
    assert [v.gain for v in outcomes] == expected["gain_if_eligible"]
    expensive = tuple(
        Window(*args)
        for args in zip(spec["off"], spec["observe"], spec["expensive_apply"], strict=True)
    )
    assert [w.observe - w.apply for w in expensive] == expected["expensive"]["saving_vs_observe"]
    assert [w.savings for w in expensive] == expected["expensive"]["saving_vs_off"]
    assert choice(windows=expensive).action == expected["expensive"]["decision"]


@pytest.mark.parametrize(
    "bad",
    [
        replace(measured, scope="other"),
        replace(measured, consistent=False),
        replace(measured, reconciled=False),
        replace(measured, metrics=(("reader_B", 0),)),
        replace(measured, observed=replace(stamp, plan=6)),
        replace(measured, observed=replace(stamp, sampled_us=104_001)),
    ],
)
def test_invalid_measurements_never_buy_eligibility(bad):
    assert choice(candidate=bad).action == Action.REJECT
    assert choice(candidate=bad, applied=True).action == Action.ROLLBACK
    assert choice(candidate=bad, baseline=bad, applied=True).action == Action.HOLD
    assert choice(baseline=bad).action == Action.SWITCH
    assert choice(baseline=bad, windows=()).action == Action.HOLD


def test_observation_churn_and_bad_inputs():
    assert (
        choice(windows=pair[:1]).action
        == choice(policy=replace(evaluation, horizon=None)).action
        == Action.KEEP
    )
    assert choice(age=1).gain is None
    assert choice(applied=True).gain < 0
    assert choice(applied=True, windows=(Window(10, 15, 20),) * 2).action == Action.ROLLBACK
    for invalid in (
        lambda: replace(stamp, generation=True),
        lambda: Capacity("slots", 1, -1, 0),
        lambda: Pool(active, frozenset("A"), frozenset()),
        lambda: Window(1, True, 1),
        lambda: replace(evaluation, ceilings=(("misses", 1), ("misses", 0))),
    ):
        with pytest.raises(Failure):
            invalid()


def test_binary_cost_rule_matches_placement_kernel(kernel_path):
    with Kernel(kernel_path) as kernel:
        for setup in (8, 9, 10):
            for age in (1, 2):
                table = [
                    trial("LL", [w.off for w in pair], 0),
                    trial("II", [w.apply for w in pair], setup),
                ]
                spec = controller(table, k=2, h=4, margin=3, rank=None, search="listed")
                selected = kernel("selectPlan", **dict(spec, age=age))["selected"]
                decision = choice(policy=replace(evaluation, setup=setup), age=age)
                assert (selected["layout"] == "II") == (decision.action == Action.SWITCH)
