"""Read the same first result in the strategy, order and history domains."""

from copy import deepcopy

import pytest
from qmtl import Failure, Quotes, Recording, campaign, read_strategy, simulate
from qmtl_runtime.transport import encode

from examples.python.operations import confirm_bid
from examples.python.optional_input import watch
from scripts.first_result_cases import recordings, verify


def test_named_data_and_review_history(world):
    owner, paper = world
    strategy = Quotes("X", 5, 12, 2, 1)
    for name, data, options in (
        ("day", "day1", {}),
        ("gap", "gap", {}),
        ("history", "gap", dict(action=campaign("demo", "A"))),
    ):
        run = paper.submit(strategy, data=data, **options).wait()
        report = run.summary()
        verify(name, report, run.result())
        assert report == run.status()
    assert report["first_input_hold"]["row"] is None
    owner.operate("world", dict(op="permission", read=False, subject="researcher"))
    with pytest.raises(Failure, match="read_revoked"):
        run.status()
    assert run.summary() == report


def test_summary_matches_each_phase_of_the_same_tapes(world):
    _, paper = world
    paper.register(watch)
    paper.register(confirm_bid)
    for name, declaration, tape in recordings():
        strategy = read_strategy(encode(declaration))
        data = Recording(tape)
        evaluation = paper.submit(strategy, data=data).wait()
        simulation = paper.submit(strategy, data=data, action=simulate).wait()
        outcomes = []
        for run in (evaluation, simulation):
            progress = run.result()
            verify(name, run.summary(), progress)
            previous = run.summary()
            previous["preparation"].append(0)
            assert run.summary() == paper.lookup(run.request_id).summary() != previous
            assert run.result() == progress
            outcomes.append(progress)
        assert outcomes[0]["hypothetical"] == outcomes[1]["orders"]
        assert not outcomes[0]["orders"] and not outcomes[1].get("hypothetical")


def test_hold_precedence_and_first_nonquote_result():
    from qmtl_runtime.authoring import _guidance, _observations

    timer = dict(
        event=dict(type="timer", id=7, at=[0, 0, 0]),
        automatic=True,
        judged=True,
        intent="withdraw",
        market="X",
        blocked="reservation_pending",
    )
    fill = dict(
        event=dict(type="fill", market="X", at=[1, 1, 2]),
        automatic=False,
        judged=True,
        intent="unavailable",
        missing=0,
        reason="closed.minute",
        blocked="closed.minute",
    )
    prior = deepcopy([timer, fill])
    seen = _observations([timer, fill], [])
    assert [timer, fill] == prior
    assert seen["interval_ms"] == [1, 1] and seen["first_decision"]["automatic"]
    assert seen["first_decision"]["event"] == dict(type="timer", at=[0, 0, 0])
    assert seen["hold_row"] == 1 and seen["first_input_hold"]["row"] == 2
    assert seen["first_input_hold"]["missing_end_ms"] == 0
    assert seen["input_ready"] is False
    assert _guidance("simulate", "Resume the original run.", seen) == "Resume the original run."
    assert "original simulation" in _guidance("withdraw", None, seen)
    assert _observations([], [])["input_ready"] is None
