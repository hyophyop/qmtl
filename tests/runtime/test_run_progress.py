"""Wire-level observations must make sense even when a summary agrees with them."""

import json
from pathlib import Path

import pytest
from qmtl import Failure
from qmtl.run_progress import evidence_matches
from qmtl.session import _validated_run

SPEC = json.loads(Path("contracts/fixtures/run_progress.json").read_bytes())
DATA, WANT = SPEC["input"], SPEC["expected"]


def reply(name):
    fields = dict(zip(DATA["columns"], DATA["cases"][name], strict=True))
    action = fields.pop("action")
    decision = fields.pop("decision")
    site = fields.pop("phase")
    identity = dict(run="R7", graph="G7", project="client", world="paper", artifact="A7")
    plan = dict(
        account="account", slot="buy", policy="v1", placement="worker", execution="paper", load={}
    )
    progress = dict(**fields, orders=[], trading=False)
    if name in DATA["guidance"]:
        progress["next"] = DATA["guidance"][name]
    if site is not None:
        progress["phase"] = site
    if decision is not None:
        progress.update(
            trade=False,
            proof="p7",
            binding={**identity, **plan},
            decision=dict(
                zip(DATA["decision_columns"], decision, strict=True), trade=False, revision=1
            ),
        )
    return dict(
        receipt=dict(**identity, action=action, request_id="q7", accepted=True, plan=plan),
        grant=dict(
            version=1, world="paper", action="lookup", domain="recording", read=True, trade=False
        ),
        progress=progress,
        summary={key: progress[key] for key in ("stage", "state", "complete")},
    )


@pytest.mark.parametrize("name", DATA["cases"])
def test_paper_observation(name):
    value = reply(name)
    request = dict(op="lookup", run="R7")
    if name in WANT["observe"]:
        assert _validated_run(value, request, "client") is value
    else:
        with pytest.raises(Failure, match="invalid_response"):
            _validated_run(value, request, "client")


@pytest.mark.parametrize("field", ["phase", "goal", "reason", "active"])
def test_explicit_decision_fields_cannot_be_omitted(field):
    value = reply("approved")
    del value["progress"]["decision"][field]
    with pytest.raises(Failure, match="invalid_response"):
        _validated_run(value, dict(op="lookup", run="R7"), "client")


@pytest.mark.parametrize("name", WANT["invalid_evidence"])
def test_impossible_counts_fail_before_exposing_an_observation(name):
    source, changes, summary = DATA["evidence"][name]
    original = reply(source)
    report = dict(commands=0, rows=0, hypothetical=0)
    action = original["receipt"]["action"]
    if source in DATA["guidance"]:
        report["next"] = DATA["guidance"][source]
    assert evidence_matches(action, original["progress"], report)
    assert not evidence_matches(action, original["progress"] | changes, report | summary)


def test_stop_keeps_the_journal_but_withdrawal_has_none_of_its_own():
    for name in ["record_permitted", "stop_sent", "stop_ack", "withdraw_ack"]:
        original = reply(name)
        progress = original["progress"] | dict(orders=[["existing"]])
        report = dict(commands=1, rows=0, hypothetical=0)
        assert evidence_matches(original["receipt"]["action"], progress, report) is (
            name != "withdraw_ack"
        )


def test_a_recording_hold_cannot_give_replay_an_active_decision():
    held = reply("replay_failed")
    held["receipt"]["plan"]["execution"] = held["progress"]["binding"]["execution"] = "replay"
    with pytest.raises(Failure, match="invalid_response"):
        _validated_run(held, dict(op="lookup", run="R7"), "client")
