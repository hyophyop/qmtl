"""Full recorded histories and the smaller comparison response have different evidence."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from qmtl import Failure, Recording, evaluate, read_strategy, simulate
from qmtl_runtime.comparison_reply import check
from qmtl_runtime.paper import Paper
from qmtl_runtime.trace_comparison import Lookup, Observation
from qmtl_runtime.transport import encode

from scripts.comparison_state_cases import bundle, edits, history, reverse, sides, verify

SPEC = bundle()


@pytest.mark.parametrize("name", SPEC["input"]["cases"])
def test_first_difference_and_recovery_on_both_sides(world, name):
    _, paper = world
    a, b, tape = sides(SPEC, name)
    left, right = [
        paper.submit(read_strategy(encode(plan)), data=Recording(tape), action=mode).wait()
        for plan, mode in ((a, evaluate), (b, simulate))
    ]
    report = left.compare(right)
    verify(SPEC, name, report)
    assert right.compare(left) == reverse(report)
    for _, changed in edits(SPEC, name, report):
        with pytest.raises(Failure, match="invalid_response"):
            check(changed, left.receipt, right.receipt)
        with pytest.raises(Failure, match="invalid_response"):
            check(reverse(changed), right.receipt, left.receipt)
    for key, run in (("left", left), ("right", right)):
        observed = run.trace()
        for _, altered in history(SPEC, name, key, observed):
            with pytest.raises(Failure, match="invalid_response"):
                Observation.read(run.receipt, altered)
            prefix = dict(altered, state="propagated", stage="propagated", complete=False)
            with pytest.raises(Failure, match="invalid_response"):
                Observation.read(run.receipt, prefix)
        assert Observation.read(run.receipt, observed).complete
    assert left.compare(right) == report


def test_even_an_unreported_row_must_be_valid_before_comparing(world):
    _, paper = world
    raw, _, tape = sides(SPEC, "slot")
    a = paper.submit(read_strategy(encode(raw)), data=Recording(tape)).wait()
    raw, _, tape = sides(SPEC, "units")
    b = paper.submit(read_strategy(encode(raw)), data=Recording(tape)).wait()
    assert a.compare(b)["status"] == "different_input"

    def request(run):
        receipt = run.receipt
        return Lookup(run.run, run.request_id, receipt["plan"], receipt["plan"]["artifact"]).wire()

    readings = {r.run: r.trace() for r in (a, b)}
    original = deepcopy(readings[a.run])
    service = SimpleNamespace(
        settings=SimpleNamespace(project=a.receipt["project"]), handle=lambda call: readings[call["run"]]
    )

    def compare(right):
        return Paper.compare(
            service, dict(op="compare", subject="reader", left=request(a), right=request(right))
        )

    assert compare(a)["status"] == "complete"
    assert compare(b)["status"] == "different_input"
    readings[a.run]["rows"][-1]["private"]["version"] = 1000
    for right in (a, b):
        with pytest.raises(Failure, match="invalid_response"):
            compare(right)
    readings[a.run] = original
    assert compare(a)["status"] == "complete"
    assert compare(b)["status"] == "different_input"
