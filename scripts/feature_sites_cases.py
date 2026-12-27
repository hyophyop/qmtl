"""Public strategy examples with their independent feature and refusal expectations."""

import json
from copy import deepcopy

from .strategy_cases import FIXTURES

CASE = json.loads((FIXTURES / "feature_sites.json").read_bytes())
INPUT, WANT = CASE["input"], CASE["expected"]


def declarations():
    result = dict(INPUT["examples"])
    for name, (filename, *parts) in INPUT["forms"].items():
        form = json.loads((FIXTURES / filename).read_bytes())["input"]
        for key in parts:
            form = form[key]
        result[name] = form
    empty = deepcopy(result["mixed"])
    empty["decision"]["output"] = ["empty"]
    result["without_output"] = empty
    constant = deepcopy(result["mixed"])
    constant["decision"].pop("share_calls")
    for row in constant["decision"]["updates"]:
        row[2] = ["bool", True]
    constant["ports"] = [constant["ports"][0]]
    result["constant_updates"] = constant
    return result


def refusals():
    for (case, absent), error in zip(INPUT["absent"], WANT["first"], strict=True):
        if error:
            yield case, absent, error
