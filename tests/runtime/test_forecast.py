"""Chronological lineage and non-trading research through actual processes."""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import secrets
import shlex
import sqlite3

import pytest

from scripts import confirmation_checks as checks, receipt_checks, study_append

from qmtl_runtime.deployment import Deployment
from qmtl_runtime.transport import Failure
from scripts.forecast_checks import exercise, inspect
from scripts.forecast_cases import WANT, decision, grading, training


class ResearchClient:
    def __init__(self, owner):
        self.owner = owner
        self.gateway = owner.client().call

    def control(self, op, service):
        if op == "crash":
            self.owner.stop(service, crash=True)
        else:
            assert op == "start"
            self.owner.start(service)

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

        observed = [
            forecast_repair.exercise(client, client.control, owner.data, kind)
            for kind in forecast_repair.DAMAGE["faults"]
        ]
        forecast_repair.verify(observed)


def test_check_and_original_are_independent_prerequisites_for_reuse():
    from qmtl_runtime.forecast_history import Admission, Observation, Refusal, evaluate, restore

    def point(digest):
        return Observation(11, 600, 602, 604, digest)

    sample = point("one")

    def verdict(source, check, *, committed=False):
        prior = restore([point(x) for x in source], {11: check} if check else {})
        return evaluate(prior, (sample,), committed=committed)

    assert verdict([], None) == Admission((sample,), (sample,))
    assert verdict([], None, committed=True) is Refusal.DAMAGED
    for commit in (False, True):
        assert verdict(["one"], "one", committed=commit) == Admission((sample,), ())
        for source, check in [
            ([], "one"),
            (["one"], None),
            (["one"], "two"),
            (["two"], "one"),
            (["one", "two"], "one"),
            (["two", "one"], "one"),
        ]:
            assert verdict(source, check, committed=commit) is Refusal.DAMAGED
    assert verdict(["two"], "two") is Refusal.CONTENT
    assert verdict(["two"], "two", committed=True) is Refusal.DAMAGED


def test_insert_in_any_order_matches_whole_history_on_either_side_of_a_gap():
    from itertools import combinations, product
    from qmtl_runtime.forecast_history import Admission, Observation, Refusal, evaluate, restore

    points = tuple(Observation(n, 50 * n, 80 * n, 90 * n, str(n)) for n in range(1, 7))
    for length in range(len(points)):
        for taken in combinations(points, length):
            checks = {q.seq: q.digest for q in taken}
            history = restore(reversed(taken), checks)
            assert history == taken
            for base in points:
                if base in taken:
                    continue
                for shift, receive, apply in product([-1, 0, 1], [0, 80, 81], [0, 90, 91]):
                    q = replace(
                        base,
                        event=base.event + shift,
                        received=base.received + receive,
                        applied=max(base.received + receive, base.applied + apply),
                    )
                    joined = tuple(sorted((*taken, q), key=lambda r: r.seq))
                    aligned = len({r.event - 50 * r.seq for r in joined}) == 1
                    ordered = all(
                        list(values) == sorted(values)
                        for values in ([r.received for r in joined], [r.applied for r in joined])
                    )
                    want = Admission(joined, (q,)) if aligned and ordered else Refusal.TIME
                    assert evaluate(history, (q,), committed=False) == want
                    assert evaluate(history, (q,), committed=True) is Refusal.DAMAGED


def restart_dag(owner, operation=None):
    owner.stop("dag", crash=True)
    if operation:
        with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db, db:
            operation(db)
    owner.start("dag")


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_disjoint_windows_match_before_and_after_restart(tmp_path, kernel_path, mode):
    from scripts import forecast_windows

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        client = ResearchClient(owner)
        result = forecast_windows.exercise(client, client.control, owner.data)
        forecast_windows.verify(result)


def test_unknown_neighbour_cannot_admit_a_new_window_until_repaired(tmp_path, kernel_path):
    from scripts.forecast_windows import window, CHECKS

    with Deployment(tmp_path, kernel_path, mode="distributed", diagnostics=True) as owner:
        client = ResearchClient(owner)
        for kind in ("missing_check", "missing_result", "unreadable_seq"):
            first = client.call("submit", request_id=kind, dag=window(kind, "left"))
            run = first["receipt"]["run"]
            original = first["progress"]["reference"]
            independent = client.submit(kind + "-right", window(kind, "right"))
            saved = []
            if kind != "missing_result":
                table, cond, args = "research_rows", "series=? and seq=10", (kind,)
            else:
                table, cond, args = "research_runs", "run=?", (run,)

            def lose(db):
                saved.append(db.execute(f"select * from {table} where {cond}", args).fetchone())
                if kind == "unreadable_seq":
                    db.execute(f"update {table} set seq='unreadable' where {cond}", args)
                else:
                    assert db.execute(f"delete from {table} where {cond}", args).rowcount == 1

            restart_dag(owner, lose)
            waiting = client.call("submit", request_id=kind + "-middle", dag=window(kind, "middle"))
            withheld = waiting["progress"]
            assert withheld["state"] == CHECKS["missing_neighbour"] and not withheld["orders"]
            assert "reference" not in withheld and not withheld["complete"]
            comparison = client.call("lookup", request_id=kind + "-right")["progress"]
            if kind == "unreadable_seq":
                assert comparison["state"] == "recovery_required"
                assert client.submit("other-clock", window("unrelated", "middle"))["complete"]
            else:
                assert comparison == independent
            other = {**window(kind, "middle"), "version": 2}
            assert client.submit(kind + "-v2", other)["complete"]

            def recover(db):
                count = db.execute(
                    "select count(*) from research_rows where series=? and version=1 and seq in (11,12)",
                    (kind,),
                ).fetchone()[0]
                assert count == 0
                if kind == "unreadable_seq":
                    db.execute("delete from research_rows where series=? and seq='unreadable'", args)
                db.execute(f"insert into {table} values(?,?,?,?,?,?)", saved[0])

            restart_dag(owner, recover)
            assert client.call("lookup", run=run)["progress"]["reference"] == original
            again = client.call("resume", run=waiting["receipt"]["run"])
            assert again["progress"]["complete"] and again["receipt"] == waiting["receipt"]


def test_two_already_completed_inconsistent_windows_are_quarantined_as_one_revision(
    tmp_path, kernel_path
):
    """Recreate two genuine independent commitments from the previous service behavior."""
    from scripts.forecast_windows import CHECKS, window

    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        client = ResearchClient(owner)
        left = client.call("submit", request_id="early", dag=window("legacy", "left"))
        saved = {}

        def isolate(db):
            for table in ("research_runs", "research_rows"):
                saved[table] = db.execute(f"select * from {table}").fetchall()
                db.execute(f"delete from {table}")

        restart_dag(owner, isolate)
        later = client.call("submit", request_id="late", dag=window("legacy", "shifted"))
        assert left["progress"]["complete"] and later["progress"]["complete"]

        def combine(db):
            for table, rows in saved.items():
                db.executemany(f"insert into {table} values(?,?,?,?,?,?)", rows)

        restart_dag(owner, combine)
        for previous in [left, later]:
            for method in ("trace", "lookup", "resume"):
                value = client.call(method, run=previous["receipt"]["run"])
                assert value["receipt"] == previous["receipt"]
                progress = value["progress"]
                assert progress["state"] == CHECKS["inconsistent_edition"]
                assert not progress["complete"] and "result" not in progress
        assert client.submit("insert", window("legacy", "right"))["state"] == "recovery_required"
        assert client.submit("other", window("separate", "left"))["complete"]
        assert client.submit("new", {**window("legacy", "left"), "version": 2})["complete"]


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_each_owner_rolls_back_only_its_unconfirmed_part(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode) as owner:
        client = ResearchClient(owner)
        checks.exercise(client, client.control, owner.data)


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_receipts_are_bound_to_plans_and_definitions(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        client = ResearchClient(owner)
        receipt_checks.exercise(client, client.control, tmp_path)


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_earlier_study_evidence_survives_later_writes(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        client = ResearchClient(owner)
        study_append.exercise(client, client.control, owner.data)


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_existing_and_new_descendants_require_the_same_parent_evidence(tmp_path, kernel_path, mode):
    from scripts import study_lineage

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        client = ResearchClient(owner)
        study_lineage.exercise(client, client.control, owner.data)


def test_reconfirm_original_receipt_before_resuming_held_children(tmp_path, kernel_path):
    from scripts.study_lineage import WANT as expected

    with Deployment(tmp_path, kernel_path, mode="distributed") as owner:
        client = ResearchClient(owner)
        model, forecast = three(client)
        source = model["reference"]
        children = [
            ("forecast", source, decision),
            ("grade", forecast["reference"], grading),
        ]
        for stage, ref, make in children:
            for key, altered in (("missing", {"run": "0" * 32}), ("wrong", {"digest": "0" * 64})):
                name = key + "-" + stage
                refused = client.submit(name, make({**ref, **altered}))
                assert refused["state"] == expected["unknown_or_foreign"][stage]
                assert client.call("resume", request_id=name)["progress"] == refused

        owner.stop("gateway")
        with closing(sqlite3.connect(owner.data / "gateway/state.sqlite")) as db, db:
            assert db.execute(
                "delete from research_reports where run=?", (source["run"],)
            ).rowcount == 1
        owner.start("gateway")
        held = client.call("submit", request_id="new-grade", dag=grading(forecast["reference"]))
        assert held["progress"]["state"] == expected["held"]
        assert client.call("lookup", request_id="study-grade")["progress"]["state"] == expected["held"]
        # Use the original receipt. There is no manual rewrite or new training run.
        assert client.call("resume", run=source["run"])["progress"] == model
        original = client.call("trace", request_id="study-grade")["progress"]
        restored = client.call("resume", request_id="new-grade")
        assert restored["receipt"] == held["receipt"]
        assert restored["progress"]["result"] == original["result"]
        assert restored["progress"]["reference"]["run"] != original["reference"]["run"]
        lookup = client.call("lookup", request_id="new-grade")
        assert restored["grant"]["action"] == "grade"
        assert lookup == {**restored, "grant": {**restored["grant"], "action": "lookup"}}
