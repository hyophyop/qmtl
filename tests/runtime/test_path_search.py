"""Causal selection, fixed replay controls, explicit unknowns and deterministic search costs."""

import json
from dataclasses import replace
from itertools import combinations, product

import pytest
from qmtl_runtime.market_stream import Route
from qmtl_runtime.path_search import (
    Event,
    Limits,
    Method,
    Prefix,
    evaluate,
    outgoing,
    routes,
    select,
)
from qmtl_runtime.transport import Failure

from scripts.path_study import CUT, FIXTURE, prefix, study

CASE = json.loads(FIXTURE.read_text())
DATA = CASE["input"]
FROZEN = prefix(DATA)
REQUIRED = frozenset({8})


def test_complete_control_matrix_retains_negative_result_and_unmeasured_counts():
    report = study()
    assert report["result"] == CASE["expected"]
    assert len(report["subsets"]) == len(DATA["targets"]) * len(Method)
    for row in report["subsets"]:
        assert 8 in row["paths"] and len(row["paths"]) == row["target"]
        assert row["field_evidence"] == "unmeasured"
        assert (row["transition"] == "committed") == (row["target"] in (4, 6))
    controls = report["uniform"]
    assert controls["subsets"]["6"] == dict(
        count=21, any_miss=1, charged_us={11: 15, 15: 5, 116: 1}
    )
    assert controls["replacement"] == dict(count=5, any_miss=0, charged_us={11: 5})
    assert [row["removed"] for row in report["replacements"] if row["method"] == "fixed"] == [None]
    assert report == study()


def test_future_unsubscribed_stale_and_other_plan_samples_cannot_rank():
    a = FROZEN.events[-1]
    missing = replace(a, event=7, subscribed=a.subscribed[1:], delays_us=a.delays_us[1:])
    old = replace(a, event=8, subscribed=(*a.subscribed[:-1], Route(8, 2)))
    stale = replace(a, event=9, due_us=100, closed_us=200)
    future = replace(a, event=10, closed_us=CUT + 1, delays_us=(1,) * 8)
    prior = replace(a, event=11, plan=2)
    rows = FROZEN.events + (missing, old, stale, future, prior)
    frozen = Prefix.freeze(1, FROZEN.paths, CUT, FROZEN.limits, rows)
    assert frozen == FROZEN
    assert select(frozen, 6, REQUIRED, Method.CONTRIBUTION) == select(
        FROZEN, 6, REQUIRED, Method.CONTRIBUTION
    )
    with pytest.raises(Failure, match="insufficient_history"):
        Prefix.freeze(1, FROZEN.paths, CUT, FROZEN.limits, rows[1:])


def test_misses_are_charged_once_and_absent_subscriptions_are_unknown():
    first = Event(7, 1, CUT + 1, CUT + 50, FROZEN.paths, (None,) * 8)
    second = replace(first, event=8, delays_us=(None,) * 7 + (4,))

    def evaluate_rows(*rows):
        return evaluate(FROZEN, (Route(8, 1),), rows, preparation_us=11, overlap_cost_us=13)

    result = evaluate_rows(first, second)
    assert result.arrivals_us == (None, 4) and result.misses == 1 and result.charged_us == 128
    with pytest.raises(Failure, match="unobserved_path"):
        evaluate_rows(replace(second, subscribed=(Route(8, 2),), delays_us=(1,)))
    with pytest.raises(Failure):
        evaluate_rows(replace(first, due_us=CUT))
    with pytest.raises(Failure):
        evaluate_rows(first, first)
    with pytest.raises(Failure):
        evaluate_rows(replace(first, plan=2))


def test_all_uniform_ranks_have_one_unique_subset_and_no_future_selection():
    values = [select(FROZEN, 6, REQUIRED, Method.RANDOM, draw=i) for i in range(21)]
    assert {routes(v.chosen) for v in values} == {
        (*subset, 8) for subset in combinations(range(1, 8), 5)
    }
    optimal = select(FROZEN, 6, REQUIRED, Method.CONTRIBUTION)
    assert (optimal.prefix_us, routes(optimal.chosen)) == min(
        (v.prefix_us, routes(v.chosen)) for v in values
    )
    for bad in (-1, 21, None, True):
        with pytest.raises(Failure):
            select(FROZEN, 6, REQUIRED, Method.RANDOM, draw=bad)
    for invalid in (frozenset({0}), frozenset({9}), frozenset({True}), frozenset(range(1, 8))):
        with pytest.raises(Failure):
            select(FROZEN, 6, invalid, Method.CONTRIBUTION)


def test_one_pass_loss_matches_all_removals_including_ties_and_misses():
    paths = FROZEN.paths[:4]
    limits = Limits(1, 8, 20, 10, 6, 64)
    for vector in product((None, 0, 4, 10), repeat=4):
        event = Event(1, 1, 0, 10, paths, vector)
        frozen = Prefix(1, paths, 10, limits, (event,))
        prices = [10 if v is None else v for v in vector]
        expected = tuple(
            min(prices[:j] + prices[j + 1 :]) - min(prices) for j in range(len(prices))
        )
        assert frozen.losses() == expected
        optimal = select(frozen, 2, frozenset(), Method.CONTRIBUTION)
        assert (optimal.prefix_us, routes(optimal.chosen)) == min(
            (min(prices[i], prices[j]), (i + 1, j + 1)) for i, j in combinations(range(4), 2)
        )
        assert outgoing(frozen, frozenset((4,)), Method.CONTRIBUTION).connection == min(
            range(1, 4), key=lambda n: expected[n - 1]
        )


def test_unopened_candidate_data_is_never_read_for_normal_replacement():
    base = prefix(DATA, FROZEN.paths[:5] + FROZEN.paths[-1:])
    variants = dict(DATA, prefix_us=[row[:5] + [0, 0] + row[7:] for row in DATA["prefix_us"]])
    changed = prefix(variants, base.paths)
    assert changed == base
    assert outgoing(base, REQUIRED, Method.CONTRIBUTION) == Route(5, 1)
    assert outgoing(base, REQUIRED, Method.FIXED) is None
    assert outgoing(base, frozenset(routes(base.paths)), Method.CONTRIBUTION) is None


def test_budget_and_sample_validation_precede_exhaustive_search():
    for change in (dict(max_combinations=20), dict(max_probes=755)):
        budget = replace(FROZEN.limits, **change)
        with pytest.raises(Failure, match="search_limit"):
            select(replace(FROZEN, limits=budget), 6, REQUIRED, Method.CONTRIBUTION)
    with pytest.raises(Failure):
        replace(FROZEN, events=FROZEN.events[::-1])
    row = FROZEN.events[0]
    for change in (
        dict(delays_us=(-1,) * 8),
        dict(delays_us=(101,) * 8),
        dict(delays_us=(True,) * 8),
        dict(subscribed=(Route(1, 1),) * 8),
        dict(subscribed=row.subscribed[:7]),
        dict(closed_us=row.due_us - 1),
        dict(event=False),
    ):
        with pytest.raises(Failure):
            replace(row, **change)


def test_uniform_control_preserves_every_rank_with_and_without_mandatory_paths():
    for locked in (frozenset(), frozenset({8}), frozenset({2, 4, 6})):
        for target in range(max(1, len(locked)), 9):
            expected = [c for c in combinations(range(1, 9), target) if locked <= set(c)]
            assert [
                routes(select(FROZEN, target, locked, Method.RANDOM, draw=i).chosen)
                for i in range(len(expected))
            ] == expected


def test_frozen_rows_share_immutable_source_values_until_a_miss_needs_charging():
    rows = FROZEN.events
    new = Prefix.freeze(1, FROZEN.paths, CUT, FROZEN.limits, rows)
    assert all(a is b for a, b in zip(new.events, rows, strict=True))
    assert all(a is b.delays_us for a, b in zip(new.matrix, rows, strict=True))
    misses = replace(rows[0], delays_us=(None,) * 8)
    altered = replace(FROZEN, events=(misses, *rows[1:]))
    assert altered.matrix[0] == (100,) * 8 and misses.delays_us == (None,) * 8
