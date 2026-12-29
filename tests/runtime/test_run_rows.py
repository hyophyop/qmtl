"""Reject contradictions anywhere in one paper result, keeping the original usable."""

from copy import deepcopy

import pytest
from qmtl import Failure, Recording, evaluate, read_strategy, simulate
from qmtl.session import _validated_run
from qmtl_runtime.checkpoint import verify_history
from qmtl_runtime.private_state import continuous
from qmtl_runtime.transport import encode

from scripts.run_row_cases import bundle, row_cases

SPEC = bundle()


def test_all_observed_rows_before_exposing_a_handle(world):
    _, paper = world
    for action, mode in (("evaluate", evaluate), ("simulate", simulate)):
        covered = []
        for name, (strategy, tape) in SPEC["recordings"].items():
            handle = paper.submit(
                read_strategy(encode(strategy)), action=mode, data=Recording(tape)
            ).wait()
            reply = paper._session.lookup(run=handle.run)
            project = reply["receipt"]["project"]
            request = dict(op="lookup", run=handle.run)
            before = deepcopy(reply)
            good, errors, labels = row_cases(SPEC, name, action, reply)
            covered.extend(labels)
            for part in good:
                assert _validated_run(part, request, project) == part
            for bad in errors:
                with pytest.raises(Failure, match=SPEC["expected"]["invalid"]):
                    _validated_run(bad, request, project)
            assert _validated_run(reply, request, project) == before
            assert handle.result() == before["progress"]
        assert sorted(covered) == sorted(SPEC["input"]["edits"])


def snapshot(number, **values):
    return dict(private=dict(version=number, values=values))


def test_same_value_writes_initial_values_and_empty_state():
    strategy = {"ir": 3, "decision": {"op": "handle@1", "state": ["ready", False]}}
    rows = [snapshot(n, ready=flag) for n, flag in [(0, False), (1, True), (2, True), (2, True)]]
    assert continuous(strategy, rows)
    verify_history(strategy, rows)
    for wrong in (
        snapshot(0, ready=True),
        snapshot(0, ready=0),
        snapshot(1, ready=["ticks", 1]),
        snapshot(2, ready=True),
        snapshot(False, ready=False),
        snapshot(0, foreign=True),
        snapshot(1),
        {"private": None},
        {},
    ):
        assert not continuous(strategy, [wrong])
        with pytest.raises(Failure, match="recovery_required"):
            verify_history(strategy, [wrong])
    empty = {"ir": 3, "decision": {"op": "rule@1", "updates": []}}
    assert continuous(empty, [snapshot(0), snapshot(0)])
    assert not continuous(empty, [snapshot(0), snapshot(1)])
    assert not continuous(empty, [{}])
    assert continuous({"ir": 2}, [{}])
    assert not continuous({"ir": 2}, [snapshot(0)])
    assert continuous({}, [])


@pytest.mark.parametrize(
    "updates",
    [
        [["value", ["lots", 1], []], ["value", ["lots", 1], []]],
        [["value", ["lots", True], []]],
        [["value", ["lots", 2**63], []]],
        [["value", ["ticks", -(2**63) - 1], []]],
        [["value", ["lots", 1]]],
        None,
    ],
)
def test_invalid_declarations_cannot_define_valid_observations(updates):
    strategy = {"ir": 3, "decision": {"op": "rule@1", "updates": updates}}
    assert not continuous(strategy, [snapshot(0, value=["lots", 1])])
