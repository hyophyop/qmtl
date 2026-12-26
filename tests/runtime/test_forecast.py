"""Chronological lineage and non-trading research through actual processes."""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import secrets
import shlex
import sqlite3

import pytest

from qmtl_runtime.deployment import Deployment
from qmtl_runtime.transport import Failure
from scripts.forecast_checks import exercise, inspect
from scripts.forecast_cases import WANT, decision, grading, training


class ResearchClient:
    def __init__(self, owner):
        self.gateway = owner.client().call

    def call(self, op, *, expect=None, **params):
        if op == "submit":
            params.setdefault("world", "research")
        body = dict(op=op, **params)
        if expect:
            with pytest.raises(Failure) as err:
                self.gateway(body)
            assert err.value.code == expect, (body, err.value)
            return err.value.response()
        return self.gateway(body)

    def submit(self, key, dag):
        return self.call("submit", request_id=key, dag=dag)["progress"]


def three(client):
    fit = client.submit("study-fit", training())
    pred = client.submit("study-forecast", decision(fit["reference"]))
    client.submit("study-grade", grading(pred["reference"]))
    return fit, pred


def test_observed_replay_and_review_of_prior_results(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        client = ResearchClient(owner)
        full = exercise(client, client.call("ready"))
        chain = full["chain"]
        model = chain["fit"]["progress"]["reference"]
        prediction = chain["forecast"]["progress"]["reference"]
        owner.stop("dag", crash=True)
        owner.start("dag")
        owner.stop("gateway", crash=True)
        owner.start("gateway")
        assert inspect(client, owner.build) == chain
        owner.operate("world", dict(op="permission", subject="researcher", read=False))
        for op in ("lookup", "resume", "trace"):
            client.call(op, request_id="study-grade", expect="read_revoked")
        client.call("submit", request_id="study-fit", dag=training(), expect="read_revoked")
        owner.operate("world", dict(op="permission", subject="researcher", read=True))
        renewed = inspect(client, owner.build)
        for stage, before in chain.items():
            # Only present access changes. The earlier result and its
            # acceptance times remain bound to the original submission.
            assert renewed[stage] == {
                **before,
                "grant": {**before["grant"], "version": before["grant"]["version"] + 2},
            }

        assert client.submit("reverse", decision(prediction))["state"] == "model_not_allowed"
        assert client.submit("reverse-grade", grading(model))["state"] == "prediction_not_allowed"
        assert (
            client.submit("other-series", {**decision(model), "series": "different"})["state"]
            == "different_lineage"
        )

        # The research DAG has no dependency on availability of an unrelated feed.
        owner.stop("questdb")
        owner.stop("events", crash=True)
        assert client.call("ready")["actions"]["fit"] == "ready"
        feature = ["stored@1", ["integer@1", ["maximum@1", ["spread@1"], ["ticks@1", 2]]]]
        nested = client.submit("nested", {**training(), "feature": feature})
        assert nested["result"]["buckets"] == [[2, 3, 6], [3, 1, 2], [4, 0, 1]]
        forecast = client.submit("nested-prediction", decision(nested["reference"]))
        assert forecast["result"]["score"]["rate"] == [1, 2]
        assert forecast["result"]["reason"] == "reconciliation_required"
        assert not forecast["orders"] and not forecast["trading"]
        assert client.submit("again-grade", grading(prediction))["result"] == WANT["grade"]


def test_identity_includes_original_request_and_cross_build_lineage(tmp_path, kernel_path):
    root = tmp_path / "project"
    with Deployment(root, kernel_path, mode="distributed", diagnostics=True) as owner:
        client = ResearchClient(owner)
        fit, pred = three(client)
        chain = inspect(client, owner.build)
        initial = owner.build
        # Two builds with the same observed functionality must not grant each
        # other authority to extend an existing chain.
    replacement = tmp_path / "second"
    replacement.write_text("#!/bin/sh\nexec " + shlex.quote(str(kernel_path)) + ' "$@"\n')
    replacement.chmod(0o500)
    with Deployment(root, replacement, mode="distributed", diagnostics=True) as owner:
        client = ResearchClient(owner)
        assert owner.build != initial
        for action, previous in chain.items():
            traced = client.call("trace", request_id="study-" + action)
            assert traced["receipt"] == previous["receipt"]
            assert traced["progress"]["trace"]["current_artifact"] == owner.build
            assert traced["progress"]["reference"] == previous["progress"]["reference"]
            assert traced["progress"]["result"] == previous["progress"]["result"]
        assert client.submit("study-fit", training()) == fit
        for name, sample in [
            ("foreign-model", decision(fit["reference"])),
            ("foreign-prediction", grading(pred["reference"])),
        ]:
            progress = client.submit(name, sample)
            assert not progress["complete"] and progress["state"] == "artifact_mismatch"
            assert not progress["orders"] and "result" not in progress
        assert client.submit("copy", training())["reference"] != fit["reference"]


def test_research_inputs_are_validated_before_receipt(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="distributed") as owner:
        client = ResearchClient(owner)
        client.call("submit", world="other", dag=training(), request_id="other", expect="unknown_world")
        model = client.submit("good", training())["reference"]
        depth = ["spread@1"]
        for _ in range(7):
            depth = ["integer@1", depth]
        assert client.submit("max-depth", {**training(), "feature": depth})["complete"]
        cases = [
            {**training(), "feature": ["integer@1", depth]},
            {**training(), "feature": ["maximum@1", ["spread@1"]]},
            {**training(), "feature": ["ticks@1", True]},
            {**training(), "feature": ["stored@1", ["missing@2"]]},
            {**training(), "feature": ["ticks@1", -1]},
            {**training(), "feature": ["ticks@1", 2**63]},
            {**training(), "version": 0},
            {**training(), "version": True},
            {**training(), "ir": 2},
            {**training(), "method": "unknown"},
            {**training(), "horizon_ms": 40},
            {**training(), "series": "a b"},
            {**training(), "market": "X" * 81},
            {**training(), "method": "bidRise@1", "labels": []},
            {**training(), "quotes": training()["quotes"][:1]},
            {**training(), "quotes": [[1, 100, 102, 101, 12, 13], [2, 150, 151, 152, 15, 16]]},
            {**training(), "quotes": [[1, 100, 102, 102, 12, 13], [2, 150, 151, 152, 15, 15]]},
            {**training(), "quotes": [[1, 100, 102, 102, 12, 13], [3, 150, 151, 152, 15, 16]]},
            {**training(), "quotes": [[1, 100, 102, 102, 12, 13], [2, 149, 151, 152, 15, 16]]},
            {
                **training(),
                "quotes": [[i + 1, i * 50, i * 50, i * 50, 10, 11] for i in range(257)],
                "completed_ms": 15000,
            },
            decision({"run": "bogus", "digest": "q" * 64}),
            {**decision(model), "score": [9, 10]},
            {
                **decision(model),
                "quote": [11, 2**63 - 1, 2**63 - 1, 2**63 - 1, 1, 5],
                "cut_ms": 2**63 - 1,
            },
            {
                **decision(model),
                "policy": {**decision(model)["policy"], "size": {"up_to": 2, "down_to": 3}},
            },
            {**grading(model), "prediction": model | dict(fit="custom")},
        ]
        for index, dag in enumerate(cases):
            key = "deny" + str(index)
            with pytest.raises(Failure):
                client.submit(key, dag)
            client.call("lookup", request_id=key, expect="not_found")
        assert client.submit("good", training())["reference"] == model


def test_durable_failure_and_no_partial_input_reservation(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="distributed", diagnostics=True) as owner:
        client = ResearchClient(owner)
        owner.operate("gateway", dict(op="hold_stage", stage="accepted"))
        early = client.submit("late-parent", training())
        assert not early["complete"] and not early["orders"] and not early["trading"]
        expected = client.call("lookup", request_id="late-parent")
        receipt = expected["receipt"]
        planned = client.submit("planned", training(revised=True))
        assert not planned["complete"]
        owner.operate("gateway", dict(op="hold_stage", stage=None))
        complete = client.call("resume", run=receipt["run"])
        assert complete["receipt"] == receipt and complete["progress"]["complete"]
        # A refused input that conflicts near the end cannot lock the prefix.
        first = training()
        first["quotes"] = [
            [9, 500, 501, 502, 100, 104],
            [10, 550, 560, 575, 101, 106],
            [11, 600, 602, 604, 1, 2],
        ]
        first["completed_ms"] = 610
        denied = client.submit("conflict", first)
        assert not denied["complete"] and denied["state"] == "source_conflict"
        assert client.submit("normal", decision(complete["progress"]["reference"]))["complete"]
        assert client.call("resume", request_id="conflict")["progress"] == denied
        assert client.submit("planned", training(revised=True))["complete"]


def test_corrupted_ancestor_withholds_descendants_and_preserves_other_series(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="distributed") as owner:
        client = ResearchClient(owner)
        fit, pred = three(client)
        separate = client.submit("other", {**training(), "series": "unrelated"})
        owner.stop("dag")
        with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db, db:
            changed = db.execute(
                "update research_runs set outcome=? where run=?", (b"{}", fit["reference"]["run"])
            )
            assert changed.rowcount == 1
        owner.start("dag")
        for kind in ("fit", "forecast", "grade"):
            for op in ("lookup", "resume"):
                invalid = client.call(op, request_id="study-" + kind)["progress"]
                assert invalid["state"] == "recovery_required" and not invalid["complete"]
                assert "result" not in invalid and "reference" not in invalid
                assert invalid["trading"] is False and invalid["orders"] == []
        more = client.submit("tainted", grading(pred["reference"]))
        assert not more["complete"] and "result" not in more
        assert client.call("lookup", request_id="other")["progress"] == separate


def test_lost_committed_result_does_not_become_a_new_submission(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="distributed") as owner:
        client = ResearchClient(owner)
        trained, forecast = three(client)
        owner.stop("dag")
        with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db, db:
            db.execute("delete from research_runs where run=?", (forecast["reference"]["run"],))
        owner.start("dag")
        for op in ("lookup", "resume", "trace"):
            for kind in ("forecast", "grade"):
                missing = client.call(op, request_id="study-" + kind)["progress"]
                assert missing["state"] == "recovery_required"
                assert not missing["complete"] and "result" not in missing
        again = client.submit("study-forecast", decision(trained["reference"]))
        assert again["state"] == "recovery_required"
        assert client.call("lookup", request_id="study-fit")["progress"] == trained
        with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db:
            assert db.execute("select count(*) from research_runs").fetchone()[0] == 2


def test_two_readers_have_independent_source_and_result_ownership(tmp_path, kernel_path):
    other = secrets.token_urlsafe(32)

    class Readers(Deployment):
        def configuration(self, role):
            settings = super().configuration(role)
            if role == "gateway":
                settings["incoming"]["reviewer"] = other
            return settings

    with Readers(tmp_path, kernel_path, mode="distributed") as owner:
        first = ResearchClient(owner)
        second = ResearchClient(owner)
        second.gateway = replace(owner.client(), token=other).call
        model, prediction = three(first)
        second.call("trace", run=model["reference"]["run"], expect="not_found")
        assert second.submit("copy", decision(model["reference"]))["state"] == "model_not_allowed"
        invalid = second.submit("grade", grading(prediction["reference"]))
        assert invalid["state"] == "prediction_not_allowed"
        revised = dict(training(revised=True), version=1)
        alternate = second.submit("study-fit", revised)
        assert alternate["complete"] and alternate["reference"] != model["reference"]
        assert first.submit("study-fit", training()) == model
        assert first.submit("overwrite", revised)["state"] == "source_conflict"
        assert second.submit("original", training())["state"] == "source_conflict"


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_missing_or_inconsistent_sequence_cannot_be_reopened_by_a_new_id(tmp_path, kernel_path, mode):
    from scripts import forecast_repair

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        client = ResearchClient(owner)

        def control(op, service):
            if op == "crash":
                owner.stop(service, crash=True)
            else:
                assert op == "start"
                owner.start(service)

        observed = [
            forecast_repair.exercise(client, control, owner.data, kind)
            for kind in forecast_repair.DAMAGE["faults"]
        ]
        forecast_repair.verify(observed)


def test_check_and_original_are_independent_prerequisites_for_reuse():
    from qmtl_runtime.forecast import Integrity, compare_quote

    def verdict(source, check, *, committed=False):
        return compare_quote("one", check, frozenset(source), committed=committed)

    assert verdict([], None) is Integrity.NEW
    assert verdict([], None, committed=True) is Integrity.DAMAGED
    for commit in (False, True):
        assert verdict(["one"], "one", committed=commit) is Integrity.VERIFIED
        for source, check in [
            ([], "one"),
            (["one"], None),
            (["one"], "two"),
            (["two"], "one"),
            (["one", "two"], "one"),
        ]:
            assert verdict(source, check, committed=commit) is Integrity.DAMAGED
    assert verdict(["two"], "two") is Integrity.CONFLICT
    assert verdict(["two"], "two", committed=True) is Integrity.DAMAGED
