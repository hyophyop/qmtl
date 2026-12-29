"""Derive retained commands from the reviewed market's independent postings."""

import json
from pathlib import Path

FIXTURES = Path("contracts/fixtures")
SPEC = json.loads((FIXTURES / "rechecked_commands.json").read_bytes())
DATA, WANT = SPEC["input"], SPEC["expected"]


def test_retained_prefixes_follow_the_same_review_and_never_grant_permission():
    recorded = json.loads((FIXTURES / f"{DATA['source']}.json").read_bytes())["expected"]
    assert DATA["posted"] == recorded["postings"]
    assert DATA["orders"] == recorded["orders"]
    assert WANT["new_permission"] is WANT["complete"] is False
    assert sorted(WANT["retain"] + WANT["refuse"]) == sorted(DATA["cases"])
    for key in WANT["retain"]:
        trace, stage, n, m, change = DATA["cases"][key]
        actions = DATA["traces"][trace]
        assert actions[:4] == ["approve", "activate", "apply", "reconcile"]
        assert actions[-1] == {"committed": "recheck", "propagated": "apply"}[stage]
        postings = DATA["posted"][:n]
        orders = DATA["orders"][:m]
        if change == "append_cancel":
            posting, command = DATA["cancel"]
            postings.append(posting)
            orders.append(command)
        expected = []
        for _, op, key, *tail in postings:
            if op in {"new", "amend", "cancel"}:
                expected.append([key, op, *(["X"] if op == "new" else []), *tail])
        assert expected == orders


def test_well_formed_prior_commands_cannot_be_created_before_reconciliation():
    for name in ("too_early", "no_reconciliation"):
        trace, _, n, m, change = DATA["cases"][name]
        assert "reconcile" not in DATA["traces"][trace]
        assert (n, m, change) == (2, 1, None)
        assert name in WANT["refuse"]
    assert {"other_proof", "wrong_phase", "gap", "wrong_target", "after_stop"} <= set(
        WANT["refuse"]
    )


def test_zero_commands_requires_a_journal_without_requests():
    for name in ("empty", "mark_only", "hidden_new", "hidden_after_apply"):
        _, _, n, count, change = DATA["cases"][name]
        assert count == 0 and change is None
        requests = [op for _, op, *_ in DATA["posted"][:n] if op in {"new", "amend", "cancel"}]
        assert (name in WANT["retain"]) is (not requests)
    assert DATA["posted"][0][1] == "mark"
    assert DATA["posted"][1] == [2, "new", "O8", 4, 1]
