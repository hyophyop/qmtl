"""Deadline, omission and selection regressions independent of host performance."""

from copy import deepcopy
import pytest

from qmtl_runtime.kernel import Kernel
from scripts.latency_metrics import arithmetic, distribution, nearest, Outcome, population
from scripts.latency_inputs import LOAD, EXPECTED
from scripts.placement_trial import arithmetic as spikes, enumeration, adoption, table


def test_tail_does_not_hide_a_missing_order():
    results = arithmetic()
    assert results["overall"]["p999"] == 80_000_000
    assert results["required"]["p999"] is None
    assert results["after_revocation"]["denominator"] == 490
    assert results["partial"]["missed"] == 500
    assert population([])["p50"] is None
    assert distribution([1] * 9999)["p999"] is None
    assert distribution([1] * 10000)["p999"] == 1
    assert not Outcome("new", 5_000_000, 1_000_000, True).late
    assert Outcome("new", 5_000_001, None, True).late
    with pytest.raises(ValueError):
        Outcome("new", 4, None, False)
    savings = LOAD["placement"]["samples"]
    assert min(savings) == EXPECTED["min_savings_us"]
    assert nearest(savings, *LOAD["placement"]["lower_fraction"]) == EXPECTED["lower_quartile_us"]


def test_complete_vs_pruned_and_future_holdout(kernel_path):
    meta = dict(training=[1, 65], future=[65, 75], margin_ns=30)

    def fake(cost):
        window = dict(cost=cost, misses={"A": 0, "B": 0}, queue_misses=0)
        return {"setup": 50, "windows": [deepcopy(window) for _ in range(75)]}

    paths = {k: fake(n) for k, n in [("LL", 170), ("II", 140), ("LI", 163), ("IL", 172), ("one", 80)]}
    paths["LI"]["windows"][60]["misses"]["B"] = 1
    with Kernel(kernel_path) as kernel:
        facts, _ = enumeration(kernel)
        assert facts["cost_gap"] == 10 and len(spikes(kernel)) == 6

        def run(k=16, h=10, spikes=0, rank=None):
            return adoption(kernel, meta, paths, k=k, h=h, spikes=spikes, rank=rank)

        for k in [4, 16, 64]:
            perfect = run(k)
            assert perfect["selected"]["layout"] == "II"
            assert perfect["paired_net_ns"] + perfect["search_ns"] == 250
            assert run(k, 2)["selected"]["kind"] == "keep"
        assert run(spikes=1)["switches"] == 0
        assert run(spikes=1, rank=[1, 5])["switches"] == 1
        assert table(paths, meta, 16, 0)[2]["refusal"] == "deadline_B"
        paths["II"]["windows"][66]["misses"]["B"] = 2
        paths["II"]["windows"][66]["cost"] = 2000
        changed = run()
        assert changed["selected"] == perfect["selected"]
        assert changed["violations"]["B"] == 2 and changed["paired_net_ns"] < 0
        for p in paths.values():
            p["windows"][64]["queue_misses"] = 1
        assert run()["selected"]["kind"] == "hold"
