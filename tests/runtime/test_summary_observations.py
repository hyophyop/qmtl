"""Both versions of the summary must describe the observed run."""

from copy import deepcopy

import pytest
from qmtl import Failure, Recording, evaluate, read_strategy, simulate, worker
from qmtl.world import _run
from qmtl_runtime.transport import encode

from scripts.summary_observation_cases import bundle, cases, legacy

SPEC = bundle()


@pytest.mark.parametrize("mode", (evaluate, simulate), ids=["evaluate", "simulate"])
@pytest.mark.parametrize("name", SPEC["recordings"])
def test_edited_summary_cannot_change_the_first_attempt_or_interval(world, mode, name):
    _, paper = world
    raw, tape = SPEC["recordings"][name]
    run = paper.submit(read_strategy(encode(raw)), data=Recording(tape), action=mode).wait()
    original = paper._session.lookup(run.request_id)
    stable = deepcopy(original)
    good, errors, _ = cases(SPEC, name, original["receipt"]["action"], original)
    for view in good:
        assert _run(paper, view, expected=run._accepted).summary() == view["summary"]
    for bad in errors:
        with pytest.raises(Failure, match="invalid_response"):
            _run(paper, bad, expected=run._accepted)
    assert original == stable
    assert run.status() == run.summary() == original["summary"]


def test_explicit_placement_and_pre_extension_blocked_row(world):
    _, paper = world
    raw, tape = SPEC["recordings"]["closed"]
    run = paper.submit(read_strategy(encode(raw)), data=Recording(tape), placement=worker).wait()
    assert run.summary()["requested"] == run.summary()["placement"] == "worker"
    response = paper._session.lookup(run.request_id)
    data = legacy(deepcopy(response))
    first = data["progress"]["rows"][0]
    assert not first["judged"]
    first["blocked"] = "held"
    data["summary"]["intent"] = first["intent"]
    assert _run(paper, data, expected=run._accepted).summary()["intent"] == first["intent"]
    assert _run(paper, response, expected=run._accepted).summary()["intent"] == "target"


def test_lookup_without_a_handle_checks_the_request_and_the_choice_together(world):
    _, paper = world
    raw, tape = SPEC["recordings"]["pair"]
    run = paper.submit(read_strategy(encode(raw)), data=Recording(tape), action=evaluate).wait()
    original = paper._session.lookup(run.request_id)
    for requested, chosen in (
        ("auto", "worker"), ("local", "worker"), ("worker", "local"),
        (True, True), ("other", "other"), (None, None),
    ):
        bad = deepcopy(original)
        bad["receipt"]["binding"]["requested"] = bad["summary"]["requested"] = requested
        bad["receipt"]["plan"]["placement"] = bad["summary"]["placement"] = chosen
        with pytest.raises(Failure, match="invalid_response"):
            _run(paper, bad)
    assert _run(paper, original).summary() == run.summary()


def test_earlier_report_with_an_automatic_hold_and_maximum_width():
    from qmtl_runtime.first_result import consistent

    automatic = dict(
        event=dict(type="timer", at=[80, 81, 82]),
        judged=False, automatic=True, blocked="held", intent="superseded", width=(1 << 64) - 1,
    )
    report = dict(
        action="simulate", seq=None, intent="superseded", width_ticks=automatic["width"],
        interval_ms=None, decisions=0, duplicates=0,
    )
    assert consistent(report, dict(rows=[automatic]))
    assert not consistent(dict(report, interval_ms=[81, 81]), dict(rows=[automatic]))
    for bad in (1 << 64, -1, 1.0, True):
        assert not consistent(dict(report, width_ticks=bad), dict(rows=[dict(automatic, width=bad)]))
