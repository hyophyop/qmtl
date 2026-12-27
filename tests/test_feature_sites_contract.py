"""Check capability sites against independent public IR examples, without an SDK."""

import json
from copy import deepcopy
from pathlib import Path

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "feature_sites.json").read_bytes())
INPUT, WANT = CASE["input"], CASE["expected"]


def examples():
    result = dict(INPUT["examples"])
    for name, (path, *parts) in INPUT["forms"].items():
        node = json.loads((ROOT / path).read_bytes())["input"]
        for part in parts:
            node = node[part]
        result[name] = node
    no_output = deepcopy(result["mixed"])
    no_output["decision"]["output"] = ["empty"]
    result["without_output"] = no_output
    constants = deepcopy(result["mixed"])
    constants["decision"].pop("share_calls")
    for update in constants["decision"]["updates"]:
        update[2] = ["bool", True]
    constants["ports"] = [constants["ports"][0]]
    result["constant_updates"] = constants
    return result


def locate(root, pointer):
    for component in pointer[1:].split("/"):
        root = root[int(component) if isinstance(root, list) else component]
    return root


def test_first_sites_point_at_actual_operators_or_selected_policies():
    programs = examples()
    assert programs.keys() == WANT["uses"].keys()
    for name, pairs in WANT["uses"].items():
        declaration = programs[name]
        assert pairs[0] == [f"strategy@{declaration['ir']}", "/ir"]
        assert len(pairs) == len(dict(pairs))
        for feature, path in pairs[1:]:
            value = locate(declaration, path)
            if feature == "strategy-events@1":
                assert value in ("on_close@1", "on_either@1")
            elif feature == "strategy-reactions@1":
                assert value in (["is_fill"], ["armed", "cold"])
            elif feature == "operations@1":
                assert value[0] in ("op", "desk.confirm_bid")
            elif feature == "strategy-bar-age@1":
                assert value == ["rangeTicks@2", ["read", "X.minute"], 2, 62000]
            else:
                assert (feature, value) == ("strategy-call-sharing@1", "identical@1")


def test_earlier_consumer_is_not_an_execution_or_a_state_name():
    cases = examples()
    mixed, other = cases["mixed"], cases["constant_updates"]
    # The earlier assignment wins even though both sites contain the same operation.
    first = dict(WANT["uses"]["mixed"])["operations@1"]
    later = dict(WANT["uses"]["constant_updates"])["operations@1"]
    assert first.startswith("/decision/updates/") and later.startswith("/decision/output/")
    assert locate(mixed, first) == locate(mixed, later) == locate(other, later)
    assert locate(mixed, "/decision/output/1") == ["bool", False]
    assert "strategy-reactions@1" in dict(WANT["uses"]["mixed"])
    assert "strategy-reactions@1" not in dict(WANT["uses"]["without_output"])
    assert "strategy-bar-age@1" not in dict(WANT["uses"]["constant_updates"])
    assert [x[0] for x in cases["names"]["decision"]["updates"]] == ["is_fill", "op"]
    assert WANT["uses"]["names"] == [["strategy@3", "/ir"]]


def test_advertisement_order_does_not_change_first_refusal():
    for (example, absent), first in zip(INPUT["absent"], WANT["first"], strict=True):
        gaps = [(name, path) for name, path in WANT["uses"][example] if name in set(absent)]
        if not gaps:
            assert first is None
            continue
        feature, path = gaps[0]
        assert first == ["operation" if feature == "operations@1" else "strategy", feature, path]
    assert WANT["blocked"] == dict(sent=0, references=0, calls=0, commands=0)
