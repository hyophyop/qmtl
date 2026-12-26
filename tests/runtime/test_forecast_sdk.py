"""Checked declarations and receipt boundaries independent of the SDK transport."""

import asyncio
from copy import deepcopy
from dataclasses import replace

import pytest

from examples.python.forecast import study
from qmtl import AsyncSession, Failure, Session
from qmtl.forecast import (
    Account,
    Feature,
    Fit,
    Forecast,
    Grade,
    Limit,
    Model,
    Policy,
    Prediction,
    Quote,
    Series,
    Size,
)
from qmtl.session import _validated_run
from scripts.forecast_cases import check_chain, training


def fit():
    return Fit(Series("X", "demo", 1), tuple(Quote(*row) for row in training()["quotes"]), 600)


def test_no_delayed_value_or_unchecked_order():
    original = fit()
    assert original.wire() == training()
    value = original.wire()
    value["quotes"][0].clear()
    assert original.wire() == training()
    deep = Feature()
    for _ in range(7):
        deep = Feature("stored", (deep,))
    assert deep.depth() == 8
    model, prediction = Model("a" * 32, "1" * 64), Prediction("b" * 32, "2" * 64)
    quote = Quote(11, 600, 602, 604, 103, 104)
    order = Limit(102, 640)
    policy = Policy(1000, 3500, 6500, order, Size(1, 8))
    fc = Forecast(original.source, model, quote, 610, policy, Account(605, 3, 5, 5))
    for make in (
        lambda: Feature("bidRise"),
        lambda: Feature("ticks", (False,)),
        lambda: Feature("maximum", (deep, Feature())),
        lambda: replace(original, quotes=original.quotes[::2]),
        lambda: replace(original, completed_ms=574),
        lambda: replace(original, quotes=[quote, quote]),
        lambda: replace(quote, applied_ms=601),
        lambda: replace(quote, ask_ticks=quote.bid_ticks),
        lambda: replace(quote, seq=2**63),
        lambda: replace(fc, model=prediction),
        lambda: replace(fc, cut_ms=650),
        lambda: replace(fc, account=Account(611, 3, 5, 5)),
        lambda: replace(policy, flatten_bps=3500),
        lambda: replace(policy, size=Size(3, 2)),
        lambda: replace(order, ticks=0),
        lambda: Grade(original.source, model, quote, 660),
        lambda: Grade(original.source, prediction, quote, 602),
    ):
        with pytest.raises(Failure):
            make()


def test_trace_and_references_match_the_three_submissions(tmp_path, kernel_path, monkeypatch):
    monkeypatch.setenv("QMTL_KERNEL", str(kernel_path))
    with Session.local(tmp_path) as s:
        evidence = study(s)
        check_chain(evidence, s.ready()["artifact"])
        with monkeypatch.context() as legacy:
            legacy.setattr(s, "_has_forecast", False)
            with pytest.raises(Failure, match="unsupported_capability"):
                s.study(fit(), request_id="unsupported")
        with pytest.raises(Failure, match="not_found"):
            s.lookup("unsupported")
        with pytest.raises(Failure):
            Model.from_run(evidence["forecast"])
        with pytest.raises(Failure):
            Prediction.from_run(evidence["fit"])
        wanted = "example-forecast"
        for path, invalid in [
            (["receipt", "artifact"], "f" * 64),
            (["receipt", "plan", "model", "run"], "a" * 32),
            (["progress", "reference", "digest"], "1" * 64),
            (["progress", "result", "proposal", "lots"], 4),
            (["progress", "orders"], [{"kind": "limit"}]),
            (["progress", "trading"], True),
            (["progress", "trace", "input", "cut_ms"], 612),
            (["progress", "trace", "binding", "subject"], "guest"),
            (["progress", "state"], "history_ready"),
            (["progress", "trace"], None),
        ]:
            altered = deepcopy(evidence["forecast"])
            cursor = altered
            for key in path[:-1]:
                cursor = cursor[key]
            cursor[path[-1]] = invalid
            with pytest.raises(Failure, match="invalid_response"):
                _validated_run(altered, dict(op="trace", request_id=wanted), s.project)
        observed = s.study(fit(), request_id="example-fit")
        with pytest.raises(Failure, match="invalid_response"):
            _validated_run(
                observed, dict(op="submit", dag=training(True), request_id="example-fit"), s.project
            )

    async def repeat():
        async with await AsyncSession.local(tmp_path) as reopened:
            again = await reopened.study(fit(), request_id="example-fit")
            assert again == observed
            assert await reopened.trace("example-grade") == evidence["grade"]

    asyncio.run(repeat())
