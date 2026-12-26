from copy import deepcopy
from itertools import product
import pytest

from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import case
from scripts.strategy_cases import DEFINITIONS, main_case, quote, recording

DATA, EXPECTED = case("placement")


def comparison(kernel, data, layout="II", *, other=None, evaluation="incremental", details=False):
    chunks = [data["events"][i : i + 1024] for i in range(0, len(data["events"]), 1024)]
    return kernel(
        "comparePair",
        evaluation=evaluation,
        layout=layout,
        details=details,
        strategy=DEFINITIONS["B1"],
        recording={**data, "events": chunks[0]},
        continuation=chunks[1:],
        other=other or data["config"],
    )


def test_cold_and_warm_cache_reuse_with_independent_state(kernel_path):
    total = DATA["normal"]["length"]
    inputs = [quote("X", 41 + i, i * 50, 4, 9) for i in range(total)]
    data = recording(inputs)
    with Kernel(kernel_path) as kernel:
        for mode, path, method in [
            ("reference", "LL", "full"),
            ("incremental", "LL", "independent_cold"),
            ("incremental", "II", "shared_cold"),
            ("incremental", "LI", "shared_cold"),
            ("incremental", "IL", "independent_cold"),
        ]:
            row = comparison(kernel, data, path, evaluation=mode)
            assert row["first_difference"] == [None, None]
            assert row["rows"] == EXPECTED["decision_counts"]
            assert row["work"]["total"]["range"] == EXPECTED["computations"][method]
            assert row["work"]["total"]["spread"] == total * (1 if path[0] == "I" else 2)
            if mode == "incremental":
                first = comparison(kernel, recording(inputs[:1]), path)
                warm = method.replace("cold", "warm")
                assert (
                    row["work"]["total"]["range"] - first["work"]["total"]["range"]
                    == EXPECTED["computations"][warm]
                )
        # Public recording bounds do not expand for this internal control.
        with pytest.raises(Failure, match="buffer_limit"):
            kernel(
                "strategyReplay", strategy=DEFINITIONS["B1"], recording=data, evaluation="incremental"
            )


def test_private_orders_do_not_share_fill_or_reservation(kernel_path):
    data = main_case()
    with Kernel(kernel_path) as kernel:
        result = comparison(kernel, data, other={**data["config"], "inventory": 2}, details=True)
        assert result["first_difference"] == [None, None]
        assert result["A"][0]["command"][0] == "O8"
        assert result["B"][0]["command"] is None
        assert [row["event"]["id"] for row in result["B"] if row["event"]["type"] == "fill"] == []
        assert len(result["A"]) == len(result["B"]) + 2
        assert result["A"][-1]["used"] == 1 and result["B"][-1]["used"] == 0
        with pytest.raises(Failure, match="different_lineage"):
            comparison(kernel, data, other={**data["config"], "cut": 1})
        with pytest.raises(Failure, match="unqualified"):
            comparison(kernel, data, "LR")


def test_combined_plan_search_and_departure(kernel_path):
    pairs = ["".join(p) for p in product(DATA["placements"], repeat=2)]
    prices = [n for row in DATA["cost"] for n in row]
    trials = [
        dict(
            layout=p,
            cost=None if p in DATA["late"] else [n],
            refusal="deadline_B" if p in DATA["late"] else None,
            setup=50,
            crossings=p.count("R"),
        )
        for p, n in zip(pairs, prices, strict=True)
    ]
    policy = dict(
        k=1, h=10, rank=None, margin=30, residence=2, current="LL", age=3, fallback=[], trials=trials
    )
    with Kernel(kernel_path) as kernel:
        for how in ["single", "exhaustive"]:
            plan = kernel("selectPlan", search=how, **policy)
            assert plan["selected"]["layout"] == EXPECTED[how]["chosen"]
            if how == "exhaustive":
                assert plan["refused"] == [["IR", "deadline_B"]]
        shifted = deepcopy(policy)
        shifted["trials"] = [row for row in trials if row["layout"] in {"LL", "II"}]
        assert len(kernel("selectPlan", search="exhaustive", **shifted)["refused"]) == 7
        assert kernel("selectPlan", search="single", **shifted)["selected"]["kind"] == "keep"
        shifted["h"] = None
        assert kernel("selectPlan", search="listed", **shifted)["selected"]["kind"] == "keep"
        shifted["trials"][0] = dict(layout="LL", refusal="unqualified", cost=None, setup=0, crossings=0)
        assert kernel("selectPlan", search="listed", **shifted)["selected"]["kind"] == "hold"
