"""Compare offline feature locations and the first refusal before dispatch."""

from copy import deepcopy

import pytest
from qmtl import Failure, boolean, campaign, explain, full, read_strategy
from qmtl.strategy_features import unsupported
from qmtl_runtime.requirements import FEATURES, requirements
from qmtl_runtime.transport import encode

from scripts.feature_sites_cases import INPUT, WANT, declarations


def read(name):
    return read_strategy(encode(declarations()[name]))


@pytest.mark.parametrize("name", WANT["uses"])
def test_offline_explanation_locates_features_without_upgrading(name):
    p = read(name)
    before = p.export()
    diagnostic = explain(p)
    assert diagnostic["strategy"] == declarations()[name]
    assert diagnostic["required_features"] == WANT["uses"][name]
    assert diagnostic["world"] is diagnostic["build"] is diagnostic["placement"] is None
    assert diagnostic["trade"] is False
    diagnostic["required_features"].clear()
    diagnostic["strategy"].clear()
    assert p.export() == before
    assert explain(p)["required_features"] == WANT["uses"][name]


def test_edited_explanation_recomputes_first_consumer_and_history():
    p = read("mixed")
    without = p.with_output("buy", full())
    assert without.export() == read("without_output").export()
    assert explain(without)["required_features"] == WANT["uses"]["without_output"]
    revised = p.separate_calls()
    for slot in ("op", "armed"):
        revised = revised.replace_update(revised.update_for(slot)[0], boolean(True))
    assert revised.export() == read("constant_updates").export()
    assert explain(revised)["required_features"] == WANT["uses"]["constant_updates"]
    assert (explain(p)["history"], explain(revised)["history"]) == (2, 0)


def test_import_order_cannot_change_first_consumer():
    raw = deepcopy(declarations()["mixed"])
    raw["decision"]["updates"].reverse()
    raw["ports"].reverse()
    p = read_strategy(encode(raw))
    assert explain(p) == explain(read("mixed"))


@pytest.mark.parametrize("op", ["submit", "explain"])
def test_every_combination_of_declaration_features_respects_priority(op):
    for case, uses in WANT["uses"].items():
        body = dict(op=op, dag=dict(strategy=read(case).wire()))
        for mask in range(1 << len(FEATURES)):
            absent = frozenset(f for i, f in enumerate(FEATURES) if mask & (1 << i))
            first = next((pair for pair in uses if pair[0] in absent), None)
            actual = unsupported(absent, body)
            if first is None:
                assert actual is None
            else:
                assert [actual.feature, actual.consumer] == first
                assert actual.context == {"port": first[0], "consumer": first[1]}


def test_feature_and_campaign_rejections_do_not_replace_a_prior_run(world, monkeypatch):
    _, w = world
    source = read("template")
    saved = w.submit(source, data="day1", request_id="original")
    existing = w.requests()
    assert "original" in existing
    session = w._session
    with monkeypatch.context() as patch:

        def unexpected(*args, **kwargs):
            pytest.fail("a blocked declaration reached the gateway")

        patch.setattr(type(session._target.channel), "call", unexpected)
        for (name, missing), expected in zip(INPUT["absent"], WANT["first"], strict=True):
            if not expected:
                continue
            patch.setattr(session, "_missing", frozenset(missing))
            for action in (w.submit, w.explain):
                with pytest.raises(Failure, match="unsupported_capability") as err:
                    action(read(name), request_id="original")
                e = err.value
                assert [e.stage, e.context["port"], e.context["consumer"]] == expected
        patch.setattr(session, "_missing", frozenset(FEATURES))
        patch.setattr(session, "_has_campaign", False)
        with pytest.raises(Failure, match="unsupported_capability") as err:
            w.submit(read("mixed"), action=campaign("joint", "pair"))
        assert err.value.stage == "campaign"
    assert w.requests() == existing and w.lookup("original").receipt == saved.receipt
    assert w.submit(source, data="day1", request_id="original").receipt == saved.receipt


@pytest.mark.parametrize("bad", [None, {}, [], [None], ["rangeTicks@2"]])
def test_raw_negotiation_rejects_an_unreadable_expression(bad):
    raw = read("mixed").wire()
    raw["decision"]["output"] = bad
    with pytest.raises(Failure, match="invalid_input"):
        unsupported(frozenset({"operations@1"}), {"op": "submit", "dag": dict(strategy=raw)})


def test_requirement_depth_is_bounded_and_an_unknown_ir_is_not_treated_as_current():
    raw = read("mixed").wire()
    for _ in range(33):
        raw["decision"]["output"] = ["choose", ["bool", True], raw["decision"]["output"], ["empty"]]
    with pytest.raises(Failure, match="buffer_limit"):
        requirements(raw)
    with pytest.raises(Failure, match="unsupported_schema"):
        requirements(dict(raw, ir=4))


@pytest.mark.parametrize("invalid", [1, 0, None, "yes", []])
def test_only_two_boolean_values_are_accepted(invalid):
    with pytest.raises(Failure, match="unsupported_operation"):
        boolean(invalid)
    raw = read("names").wire()
    raw["decision"]["updates"][0][2] = ["bool", invalid]
    with pytest.raises(Failure):
        read_strategy(encode(raw))
    assert boolean(True).wire() == ["bool", True]


def test_registration_without_a_strategy_has_no_expression_location():
    absent = frozenset(FEATURES)
    assert unsupported(absent, {"op": "lookup"}) is None
    for action in ("operations", "register_operation"):
        missing = unsupported(absent, {"op": action})
        assert missing.stage == "operation" and missing.context == {"port": "operations@1"}
