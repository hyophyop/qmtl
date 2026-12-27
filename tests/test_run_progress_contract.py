"""Check hand-labelled observations independently of both clients and the gateway."""

import json
from pathlib import Path

SPEC = json.loads(Path("contracts/fixtures/run_progress.json").read_bytes())
DATA, WANT = SPEC["input"], SPEC["expected"]
CASES = DATA["cases"]


def test_partition_and_observation_shape():
    observe, refuse = map(set, (WANT["observe"], WANT["invalid_response"]))
    assert not observe & refuse
    assert observe | refuse == CASES.keys()
    assert all(n == 0 for n in WANT["effects"].values())
    assert all(len(case) == len(DATA["columns"]) for case in CASES.values())
    for case in CASES.values():
        if case[5] is not None:
            assert len(case[5]) == len(DATA["decision_columns"])


def test_receipt_cannot_observe_reconciliation_by_changing_the_stage():
    accepted = CASES["accepted"]
    assert accepted[1:5] == ["accepted", "accepted", False, False]
    assert CASES["false_reconciliation"] == [*accepted[:2], "reconciled", *accepted[3:]]
    assert "accepted" in WANT["observe"]
    assert "false_reconciliation" in WANT["invalid_response"]
    for name in WANT["observe"]:
        action, state, stage, done, allowed, decision, origin = CASES[name]
        assert not done or stage == "reconciled"
        if origin:
            assert (origin, stage, state) == ("accepted", "dag", "outcome_unknown")
            assert not done and not allowed
        if action != "campaign":
            assert decision is None
            assert done is (stage == "reconciled") is (state == "complete")
            assert stage == "propagated" or done or not allowed


def test_permission_and_completion_vary_independently_after_review():
    reviews = [CASES[k] for k in WANT["observe"] if CASES[k][5]]
    assert {(c[3], c[4]) for c in reviews if c[2] == "reconciled"} == {
        (False, True),
        (False, False),
        (True, True),
        (True, False),
    }
    for action, state, stage, done, allowed, decision, _ in reviews:
        phase, goal, reason, active = decision
        assert action == "campaign" and allowed is active
        assert stage == ("evaluation" if phase == "held" else phase)
        assert active is (stage == "reconciled" and goal == "record" and reason is None)
        if goal == "stop":
            assert done is (stage == "reconciled") and state == "withdrawn"
            assert not allowed
    assert CASES["record_permitted"][:3] == CASES["record_done"][:3]
    assert CASES["record_permitted"][4:] == CASES["record_done"][4:]
    assert CASES["record_permitted"][3] is False and CASES["record_done"][3] is True


def test_a_matching_count_cannot_authorize_a_command():
    corrupt = DATA["evidence"]
    assert set(WANT["invalid_evidence"]) == corrupt.keys()
    for source, progress, report in corrupt.values():
        assert source in WANT["observe"]
        assert (progress or report) and not {"state", "stage", "complete"} & report.keys()
    assert corrupt["boolean_projection_count"][2]["hypothetical"] is False
    for name in ("premature_order", "evaluation_order", "withdrawal_order", "candidate_order"):
        _, progress, report = corrupt[name]
        assert len(progress["orders"]) == report["commands"] == 1
