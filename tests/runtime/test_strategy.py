"""Decision contracts independently fixed before the executable interpreter."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from qmtl import read_strategy
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from scripts.strategy_cases import modified


CASE = json.loads(Path("contracts/fixtures/strategy.json").read_bytes())
DATA = CASE["input"]
EXPECTED = CASE["expected"]
DEFINITIONS = DATA["definitions"]


def test_relabelled_template_is_not_a_composition(kernel_path):
    with Kernel(kernel_path) as kernel:
        for original in DEFINITIONS.values():
            renamed = {**original, "ir": 3}
            with pytest.raises(Failure, match="unsupported_schema"):
                read_strategy(json.dumps(renamed).encode())
            with pytest.raises(Failure, match="unsupported_schema"):
                kernel("strategyPlan", strategy=renamed)


def test_checked_strategy_declarations(kernel_path):
    with Kernel(kernel_path) as kernel:

        def check(draft):
            return kernel("strategyPlan", strategy=draft)

        for d in DEFINITIONS.values():
            result = check(d)["logical"]
            assert result == {**d, "ports": sorted(d["ports"])}
            assert check({**d, "ports": list(reversed(d["ports"]))})["logical"] == result
            alias = dict(d)
            alias["version"] = alias.pop("ir")
            assert check(alias)["logical"] == result
        base = DEFINITIONS["B1"]
        for variant, reason in zip(DATA["variants"], EXPECTED["errors"], strict=True):
            if variant[0] in ("bind", "state"):
                continue
            draft = modified(base, variant)
            try:
                denied = check(draft)
                assert denied["port"] and denied["rejected"] == reason
            except Failure as error:
                assert error.code == reason
        registered = deepcopy(base)
        registered["ports"].append(["signal", "observed.signal", "ticks"])
        registered["decision"]["filter"] = DATA["registered"]
        assert check(registered)["logical"]["decision"]["filter"] == DATA["registered"]
        lowered = deepcopy(registered)
        lowered["decision"]["filter"]["ticks"] = ["subtract", ["signal"], ["constant", 0]]
        assert check(registered) != check(lowered)
        with pytest.raises(Failure, match="unsupported_operation"):
            lowered["decision"]["filter"]["ticks"] = ["wall_clock"]
            check(lowered)
