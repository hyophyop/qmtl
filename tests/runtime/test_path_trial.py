"""Artificial evidence for validation only, including failure of the observer control."""

import re
from dataclasses import replace
from pathlib import Path

import pytest
from qmtl_runtime.path_cost import Evaluation, Evidence
from qmtl_runtime.path_policy import Observed
from qmtl_runtime.path_trial import (
    TECHNIQUES,
    Detection,
    EndpointStats,
    Load,
    Origin,
    Reading,
    Scope,
    review,
)
from qmtl_runtime.transport import Failure

from scripts.path_study import study

SCOPE = Scope("mock", "test-host", "b", "test-build", "fixed-schedule", 6, Load.BURST, Origin.FIELD)
STAMP = Observed(2, 1, 90, 15)
STATS = EndpointStats(100, 100, 0, 0, 20, 100)
RESOURCE = dict(
    cpu_ns=65,
    rss_bytes=99,
    wire_bytes=50,
    peak_queue=2,
    recovery_us=10,
    deadline_misses=0,
    p99_us=20,
    instrumentation_ns=2,
    unresolved=0,
    leaked_slots=0,
)


def facts(key="N15"):
    rule = TECHNIQUES[key]
    detection = Detection(SCOPE, rule.bottleneck, 30, frozenset(TECHNIQUES), STAMP, "a")
    actual = {**RESOURCE, rule.guard: 0}
    policy = Evaluation("experiment", tuple((k, 110) for k in actual), 2, 4, 9, 3, 2)
    off = Reading(
        SCOPE,
        frozenset(),
        100,
        (("A", STATS), ("B", STATS)),
        STATS,
        Evidence("experiment", STAMP, True, True, tuple(actual.items())),
    )
    return dict(
        detection=detection,
        technique=key,
        policy=policy,
        off=off,
        observe=replace(off, cost=104),
        apply=replace(off, cost=95, techniques=frozenset({key})),
        rollback=off,
        plan=2,
        generation=1,
        now_us=100,
    )


def update(row, **metrics):
    changed = dict(row.evidence.metrics)
    changed.update(metrics)
    return replace(row, evidence=replace(row.evidence, metrics=tuple(changed.items())))


def test_plan_and_reports_enumerate_every_technique_and_unmeasured_physical_case():
    result = study()
    assert set(result["techniques"]) == set(TECHNIQUES) == {f"N{i:02}" for i in range(1, 21)}
    for lang in ("ko", "en"):
        doc = Path(f"docs/{lang}/verification/network_cost.md").read_text()
        assert re.findall(r"^\| (N\d\d) ", doc, re.M) == list(TECHNIQUES)
    assert all(row["evidence"] == "unmeasured" for row in result["techniques"].values())
    physical = result["physical"]
    assert len(physical) == 15
    assert {r["load"] for r in physical if r["paths"] == 6 and r["target_region"] == "Tokyo"} == {
        v.value for v in Load
    }
    for row in physical:
        assert row["evidence"] == "unmeasured"
        assert all(row[k] is None for k in ("consumers", "peer", "resources", "rollback"))


@pytest.mark.parametrize("key", list(TECHNIQUES))
def test_candidate_eligibility_is_local_and_requires_the_specific_guard(key):
    args = facts(key)
    diagnosis = args["detection"]
    assert diagnosis.candidates() == (key,)
    outcome = review(**args)
    assert outcome.retest and outcome.costs.overhead == 4 and outcome.costs.savings == 5
    assert outcome.rollback_delta == 0
    guard = TECHNIQUES[key].guard
    args["apply"] = update(args["apply"], **{guard: 111})
    assert review(**args).reason == "apply_" + guard
    args["policy"] = replace(args["policy"], ceilings=args["policy"].ceilings[:-1])
    assert review(**args).reason == "missing_limits"


@pytest.mark.parametrize(
    "bad",
    [
        dict(cause="other"),
        dict(blocked_us=0),
        dict(supported=frozenset()),
        dict(observed=replace(STAMP, plan=3)),
        dict(observed=replace(STAMP, sampled_us=101)),
    ],
)
def test_expired_unmeasured_or_unrelated_cause_cannot_select_an_optimization(bad):
    args = facts()
    args["detection"] = replace(args["detection"], **bad)
    assert not review(**args).retest


@pytest.mark.parametrize(
    "change",
    [
        dict(host="other"),
        dict(venue="other"),
        dict(period="a"),
        dict(load=Load.NORMAL),
        dict(load=Load.DISCONNECT),
        dict(build="other"),
        dict(workload="other"),
        dict(paths=8),
        dict(origin=Origin.SUBSET),
        dict(origin=Origin.SYNTHETIC),
    ],
)
def test_another_host_period_burst_or_subset_cannot_supply_missing_rollback(change):
    args = facts()
    scope = replace(SCOPE, **change)
    args["rollback"] = replace(args["rollback"], scope=scope)
    assert review(**args).reason == "rollback_scope"
    if scope.origin is not Origin.FIELD:
        args["detection"] = replace(args["detection"], scope=scope)
        assert review(**args).reason == "unmeasured"


@pytest.mark.parametrize("stage", ["off", "observe", "apply", "rollback"])
def test_each_stage_including_rollback_has_to_be_complete(stage):
    args = facts()
    row = args[stage]
    args[stage] = None
    assert review(**args).reason == "incomplete"
    args[stage] = replace(row, techniques=frozenset({"N14", "N15"}))
    assert review(**args).reason == stage + "_intervention"
    args[stage] = replace(row, evidence=replace(row.evidence, reconciled=False))
    assert review(**args).reason == stage + "_reconciliation"


@pytest.mark.parametrize("consumer", ["A", "B", "peer"])
@pytest.mark.parametrize(
    "change,why",
    [
        (dict(unique=99), "delivery"),
        (dict(duplicates=1), "delivery"),
        (dict(late=1), "deadline"),
        (dict(p99_us=22), "deadline"),
        (dict(elapsed_us=120), "throughput"),
        (dict(required=120), "work_changed"),
    ],
)
def test_one_consumer_or_the_mock_peer_can_block_a_saving(consumer, change, why):
    args = facts()
    applied = args["apply"]
    altered = replace(STATS, **change)
    if consumer == "peer":
        applied = replace(applied, peer=altered)
    else:
        rows = dict(applied.consumers)
        rows[consumer] = altered
        applied = replace(applied, consumers=tuple(rows.items()))
    args["apply"] = update(applied, deadline_misses=altered.late, p99_us=altered.p99_us)
    result = review(**args)
    assert result.reason == "apply_" + ("peer_" if consumer == "peer" else "consumer_") + why


def test_a_faster_observer_comparison_does_not_hide_regressions_against_off():
    args = facts()
    applied = args["apply"]
    args["apply"] = replace(applied, cost=102)
    assert review(**args).reason == "no_net_savings"
    args["apply"] = update(applied, deadline_misses=1)
    assert review(**args).reason == "apply_accounting"
    args["apply"] = update(applied, leaked_slots=1)
    assert review(**args).reason == "apply_obligations"
    args["apply"] = replace(applied, consumers=applied.consumers[:1])
    assert review(**args).reason == "apply_consumers"
    args["apply"] = applied
    args["rollback"] = replace(args["off"], cost=110)
    assert review(**args).reason == "rollback_regressed"


def test_profile_guided_training_period_and_input_errors():
    args = facts("N20")
    args["detection"] = replace(args["detection"], training_period="b")
    assert review(**args).reason == "no_independent_period"
    with pytest.raises(Failure):
        replace(STATS, required=True)
    with pytest.raises(Failure):
        replace(args["off"], consumers=(("A", STATS), ("A", STATS)))
    with pytest.raises(Failure):
        replace(args["detection"], supported=frozenset({"N21"}))
