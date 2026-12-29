"""Use the published submission and the private kernel independently."""

from itertools import product

import pytest

from qmtl_runtime.kernel import _answer
from qmtl_runtime.transport import Failure, encode
from scripts.dispatch_cases import case
from scripts.forecast_cases import decision, grading, training, WANT

DATA, EXPECT = case("forecast_ports")
REF = {"run": "0" * 32, "digest": "1" * 64}


def test_error_paths_and_corrected_fit_share_one_pipe(engine):
    for expr, port in zip(DATA["expressions"], EXPECT["ports"], strict=True):
        with pytest.raises(Failure) as rejected:
            engine("researchPlan", dag={**training(), "feature": expr})
        assert rejected.value.code == EXPECT["error"]
        assert rejected.value.context == {"source": EXPECT["source"], "port": port}

    fit = {**training(), "feature": DATA["legal"]}
    result = engine("researchRun", dag=fit, parents=[])
    assert result["buckets"] == WANT["buckets"]
    assert result["labels"] == WANT["labels"]
    assert result["feature"] == DATA["legal"]


def test_every_bounded_operand_can_report_a_label(engine):
    for steps in product(("input", "left", "right"), repeat=4):
        expr = [EXPECT["source"]]
        for step in reversed(steps):
            other = ["spread@1"]
            if step == "input":
                expr = ["stored@1", expr]
            elif step == "left":
                expr = ["maximum@1", expr, other]
            else:
                expr = ["maximum@1", other, expr]
        with pytest.raises(Failure) as rejected:
            engine("researchPlan", dag={**training(), "feature": expr})
        assert rejected.value.context["port"] == ".".join(("feature", *steps))

    expr = [EXPECT["source"]]
    for _ in range(7):
        expr = ["integer@1", expr]
    with pytest.raises(Failure) as last:
        engine("researchPlan", dag={**training(), "feature": expr})
    assert last.value.context["port"] == "feature" + ".input" * 7
    with pytest.raises(Failure, match="invalid_feature") as deep:
        engine("researchPlan", dag={**training(), "feature": ["integer@1", expr]})
    assert not deep.value.context


@pytest.mark.parametrize("path", ["", "i", "l", "r", "ir", "r" * 7])
def test_path_encoding_preserves_the_public_error_with_less_transfer(path):
    short = {"ok": False, "error": EXPECT["error"], EXPECT["source"]: path}
    wire = encode(short) + b"\n"
    refusal = _answer(wire, 0)
    verbose = {"ok": False, "error": refusal.code, "context": refusal.context}
    assert len(wire) < len(encode(verbose)) + 1


@pytest.mark.parametrize("path", [None, 1, "lri!", "l" * 8, "r\n"])
def test_invalid_error_payloads_cannot_invent_locations(path):
    with pytest.raises(ValueError):
        _answer(encode({"ok": False, "error": EXPECT["error"], EXPECT["source"]: path}), 0)


def test_score_extremes_and_correct_release_without_an_order_effect(engine):
    for quotes, (rate, advice, target) in zip(DATA["extremes"], EXPECT["extremes"], strict=True):
        fit = {**training(), "quotes": quotes, "completed_ms": DATA["completion_ms"]}
        early = {**fit, "completed_ms": DATA["application_ms"] - 1}
        with pytest.raises(Failure, match="future_label"):
            engine("researchRun", dag=early, parents=[])
        forecast = decision(REF)
        fixed = engine("researchRun", dag=forecast, parents=[fit])
        assert fixed["score"] == {**WANT["score"], "rate": rate}
        assert (fixed["direction"], fixed["target"]) == (advice, target)
        grade = grading(REF)
        ready = grade["quote"][3]
        with pytest.raises(Failure, match="future_label"):
            engine("researchRun", dag={**grade, "cut_ms": ready - 1}, parents=[fit, forecast])
        outcome = engine("researchRun", dag={**grade, "cut_ms": ready}, parents=[fit, forecast])
        assert outcome["brier"] == [1 - rate[0], 1]
        assert engine("researchRun", dag=forecast, parents=[fit]) == fixed
        assert "orders" not in fixed
