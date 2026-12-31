"""One paper campaign across the installed services. No trading credentials."""

from copy import deepcopy
from contextlib import closing
from dataclasses import replace
import sqlite3
import time

import pytest

from qmtl.run_progress import consistent
from qmtl.session import _validated_run
from qmtl_runtime.campaign import Campaigns, recording_failure
from qmtl_runtime.config import Settings
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.recording import parse
from qmtl_runtime.snapshots import backup, relocate
from qmtl_runtime.transport import Failure
from examples.python.review_form import instruction
from scripts.invalid_review_cases import active_paths, expires_at, invalid_review, review_paths
from scripts.lifecycle_cases import SCENARIO, WANT as TRAIL, check_stage, check_trial
from scripts.campaign_cases import DATA, WANT, query, review, submission, validate


def act(owner, request):
    response = owner.operate("world", request)
    assert owner.operate("world", request) == response
    assert response["trade"] is False
    return response


def approval(result, key, **overrides):
    values = dict(
        account=result["progress"]["binding"]["account"],
        maximum=2,
        expires=time.time_ns() + 300 * 10**9,
    )
    return review(result, "approve", key, **{**values, **overrides})


def permit(owner, result):
    call = owner.client().call
    req = result["receipt"]["request_id"]
    act(owner, approval(result, req + "_approve"))
    approved = call(query(result))
    act(owner, review(approved, "activate", req + "_activate"))
    return call(query(approved))


def pause(owner, where):
    owner.operate("dag", dict(op="hold_stage", stage=where))


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_record_only_after_reconciliation_then_stop_and_accept_late_fill(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        call = owner.client().call
        assert call(dict(op="ready"))["campaign"]["available"]
        candidate = call(submission("normal", placement="worker" if mode == "distributed" else "local"))
        progress = candidate["progress"]
        assert progress["state"] == "candidate", progress
        assert validate(candidate)["simulation"] == WANT["simulation"]
        options = dict(account="desk", maximum=2, expires=time.time_ns() + 60 * 10**9)
        assert instruction(candidate, "event1", "approve", options) == review(
            candidate, "approve", "event1", **options
        )
        for changed in (dict(proof="x"), dict(binding={**progress["binding"], "input": "other"})):
            with pytest.raises(Failure, match="different_lineage"):
                instruction(
                    {**candidate, "progress": {**progress, **changed}}, "event1", "approve", options
                )
        with pytest.raises(Failure, match="outside_approval"):
            instruction(candidate, "event1", "approve", {**options, "account": "other"})
        assert progress["account"]["members"] == [] and progress["orders"] == []
        assert progress["support"]["scope"]["observed"]["positions"] == WANT["source_positions"]
        assert progress["history"]["supplemented"] == [[DATA["backfill_ms"], 1]]
        assert call(query(candidate)) == {
            **candidate,
            "grant": {**candidate["grant"], "action": "lookup"},
        }
        lookup = query(candidate)
        resume = query(candidate, "resume")
        # A public credential cannot impersonate the operator even if both
        # clients run on the same machine.
        with pytest.raises(Failure, match="unauthorized"):
            call(approval(candidate, "spoof"))
        for attempt, why in [
            (review(candidate, "activate", "too_early"), "missing_approval"),
            (approval(candidate, "other", account="outside"), "outside_approval"),
            (approval(candidate, "low", maximum=1), "outside_approval"),
            (approval(candidate, "bad", expires=1), "expired"),
            ({**approval(candidate, "fake"), "proof": "other"}, "different_lineage"),
            ({**approval(candidate, "stale"), "revision": 2}, "version_conflict"),
            ({**approval(candidate, "forged"), "actor": "researcher"}, "invalid_input"),
        ]:
            with pytest.raises(Failure, match=why):
                owner.operate("world", attempt)
        states = [candidate]
        decision = approval(candidate, "ok")
        first = act(owner, decision)
        with pytest.raises(Failure, match="request_conflict"):
            owner.operate("world", {**decision, "maximum": 3})
        approved = call(lookup)
        states.append(approved)
        active = act(owner, review(approved, "activate", "start"))
        assert active["pending"] == [lookup["run"]]
        states.append(call(lookup))
        pause(owner, "propagated")
        states.append(call(resume))
        assert call(lookup)["progress"] == states[-1]["progress"]
        pause(owner, "first_record")
        partial = call(resume)
        states.append(partial)
        assert call(resume) == partial
        recording = call(lookup)
        before = validate(partial)
        assert before["orders"] == WANT["simulation"]["orders"]
        assert before["account"]["summary"][:3] == [1, 0, 1]
        assert not before["complete"] and before["allowed"]
        assert not before["account"]["ledger"]["reconciled"]
        stop = review(partial, "stop", "stop", scope="strategy")
        decision = act(owner, stop)
        assert decision["balances"]["desk"]["summary"][2] == WANT["partial"]["stopped_reserve"]
        states.append(call(lookup))
        assert states[-1]["progress"]["stops"][0]["pending"]
        pause(owner, "propagated")
        states.append(call(resume))
        pause(owner, None)
        stopped = call(resume)
        states.append(stopped)
        assert [s["progress"]["stage"] for s in states] == WANT["phases"]
        assert [s["progress"]["allowed"] for s in states] == WANT["active"]
        assert all(s["receipt"] == candidate["receipt"] for s in states)
        assert not stopped["progress"]["stops"][0]["pending"]
        assert stopped["progress"]["stops"][0]["applied_ns"]
        assert call(resume) == stopped
        assert stopped["progress"]["account"]["summary"][:3] == [1, 0, 1]
        late = review(stopped, "notice", "late", notice="F8")
        assert act(owner, late)["notice_applied"]
        assert not act(owner, {**late, "id": "repeat"})["notice_applied"]
        final = call(resume)
        assert len(states) + 1 == len(SCENARIO["sequence"])
        for index, response in enumerate([*states, final]):
            check_stage(response, index)
        confirmed = call(lookup)
        project = confirmed["receipt"]["project"]
        _validated_run(confirmed, lookup, project)
        _validated_run(expires_at(confirmed, -3), lookup, project)
        for name in SCENARIO["invalid_reviews"]:
            with pytest.raises(Failure, match="invalid_response"):
                _validated_run(invalid_review(confirmed, name), lookup, project)
        for name, reply, valid in (
            *active_paths(recording, SCENARIO, TRAIL), *review_paths(confirmed, SCENARIO, TRAIL)
        ):
            if valid:
                _validated_run(reply, lookup, project)
            else:
                with pytest.raises(Failure, match="invalid_response"):
                    _validated_run(reply, lookup, project)
        ledger = validate(final)["account"]
        assert ledger["summary"] == [1, 1, 0, 99590, 2, 10, -10, 100390]
        assert ledger["links"][-1]["late"]
        assert ledger["ledger"]["reconciled"]
        assert final["progress"]["orders"] == before["orders"] and not final["progress"]["allowed"]
        assert final == call(
            submission("normal", placement="worker" if mode == "distributed" else "local")
        )
        assert first["actor"] == "operator"
        assert (
            call(query(final, "trace"))["progress"]["trace"]["request"]["accepted_ns"]
            == progress["trace"]["timing"]["accepted_ns"]
        )
        conflict = submission("normal")
        conflict["dag"]["recording"]["events"][-2]["bid"] = 6
        with pytest.raises(Failure, match="request_conflict"):
            call(conflict)


def test_holds_are_explainable_without_rewriting_the_request(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call

        def held(name, expected, **changes):
            request = submission(name)
            request["dag"].update(changes)
            result = call(request)
            state = validate(result)
            assert state["state"] == expected, state
            assert state["next"] and not state["orders"] and not state["allowed"]
            assert state["account"]["summary"][:3] == [0, 0, 0]
            assert call(query(result, "resume")) == result
            with pytest.raises(Failure, match=expected):
                owner.operate("world", approval(result, name + "_approve"))
            return state

        original = submission("x")["dag"]
        partial = held("no_history", "missing_history", backfill=[])
        check_trial(partial, "no_backfill")
        assert partial["history"]["missing"] == [DATA["backfill_ms"]]
        tape = deepcopy(original["recording"])
        tape["events"] = tape["events"][:1]
        failed = held("fail", "evaluation_failed", recording=tape)
        check_trial(failed, "first_event")
        assert failed["simulation"]["quotes"] == 1
        tape = deepcopy(original["recording"])
        del tape["events"][3]
        check_trial(held("broken", "gap", recording=tape), "quote_gap")
        check_trial(held("previous", "artifact_mismatch", artifact="older"), "old_build")
        wrong = held("wrong_rules", "unqualified", load={**original["load"], "rules": 2})
        check_trial(wrong, "wrong_rules")
        for fault in ("process", "host"):
            requested = held(
                fault,
                "unqualified",
                load={**original["load"], "failure": fault, "budget_us": 5000},
                latency="required",
            )
            evidence = requested["support"]
            assert evidence["current"]["external_effect"] is None
            assert not evidence["current"]["qualified"] and not evidence["reference"]["matches_current"]
            assert ("unverified_host" in evidence["reasons"]) == (fault == "host")
            assert evidence["reference"]["batches"]["socket"]["required"][:4] == [1408, 1408, 0, 0]
        replay = held("replay", "replay_only", execution="replay")
        check_trial(replay, "replay")
        assert replay["simulation"] == WANT["simulation"]
        one = call(submission("valid"))
        assert one["progress"]["trace"]["timing"]["reused_kernel"]
        assert call(query(one))["progress"] == one["progress"]


def test_follow_the_guide_when_b_joins_only_after_a_has_filled(tmp_path, kernel_path):
    """Join the shared account after the first run has fully reconciled."""
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        a = call(submission("A", "A"))
        b = call(submission("B", "B", placement="worker"))
        assert a["receipt"]["graph"] == b["receipt"]["graph"]
        first = validate(call(query(permit(owner, a), "resume")))["account"]
        assert first["summary"] == [1, 1, 0, 99590, 2, 10, -10, 100390]
        assert first["ledger"]["by_owner"] == {"A": [2, -410, 0, 0, 10, -10]}
        # Visibility of A's account does not admit B to it.
        later = call(query(b))
        assert later["progress"]["account"] == first and not later["progress"]["allowed"]
        approved = permit(owner, later)
        assert not approved["progress"]["orders"]
        joined = validate(call(query(approved, "resume")))["account"]
        assert joined["summary"] == WANT["normal"]
        assert joined["links"][:2] == first["links"]
        assert [link["run"] for link in joined["links"]] == [
            member["receipt"]["run"] for member in (a, b) for _ in range(2)
        ]
        assert joined["ledger"]["by_owner"] == {k: [2, -410, 0, 0, 10, -10] for k in ("A", "B")}
        act(owner, review(call(query(b)), "stop", "stop_B", scope="strategy"))
        assert call(query(b, "resume"))["progress"]["state"] == "withdrawn"
        for member in (a, b):
            current = call(query(member, "trace"))
            assert current["receipt"] == member["receipt"]
            assert current["progress"]["account"]["summary"] == WANT["normal"]
            assert current["progress"]["account"]["links"] == joined["links"]


@pytest.mark.parametrize("incident", [False, True])
def test_three_consumers_separate_their_private_obligations(tmp_path, kernel_path, incident):
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        a = call(submission("one", "A"))
        b = call(submission("two", "B", placement="worker", incident=incident))
        c = call(submission("three", "C", past=True))
        assert len({case["receipt"]["graph"] for case in (a, b, c)}) == 1
        assert validate(c)["state"] == "replay_only"
        assert c["progress"]["simulation"]["quotes"] == 2
        assert c["progress"]["support"]["scope"]["observed"]["positions"] == [41, 42]
        for start in (a, b):
            assert validate(start)["simulation"] == WANT["simulation"]
            assert start["progress"]["orders"] == []
        a = permit(owner, a)
        b = permit(owner, b)
        # The dashboard is observing even if both commands use the same local id.
        after = call(query(a, "resume"))
        first = validate(after)
        reuse = first["reuse"]
        assert reuse["execution"] == "independent" and not reuse["more"]
        assert reuse["snapshot"]["as_of"] == 1050
        pairs = {r["snapshot"]["slot"]: r for r in reuse["comparisons"]}
        assert set(pairs) == {"B", "C"}
        assert pairs["C"]["snapshot"]["as_of"] == 50
        assert pairs["B"]["run"] == b["receipt"]["run"]
        for field, column in (("identical", "input_match"), ("eligible", "reuse_permission")):
            assert [pairs[slot]["calculation"][field] for slot in ("B", "C")] == (
                [False, False] if incident else WANT[column]
            )
        assert all(
            not r["selected"] and r["strategy_state"]["reason"] == "private_state"
            for r in pairs.values()
        )
        assert first["complete"] and first["account"]["summary"] == WANT["incident"]
        assert first["account"]["ledger"]["by_owner"]["B"][0] == 1
        # The second run can be stopped before the recording boundary.
        if incident:
            pause(owner, "reconciled")
            partial = call(query(b, "resume"))
            assert partial["progress"]["allowed"] and partial["progress"]["orders"] == []
            act(owner, review(partial, "stop", "withdraw_B", scope="strategy"))
            pause(owner, None)
        result = call(query(b, "resume"))
        expected = WANT["incident" if incident else "normal"]
        ledger = result["progress"]["account"]
        assert [m["slot"] for m in ledger["members"]] == WANT["world_members"]
        assert ledger["summary"] == expected
        assert result["progress"]["simulation"] == WANT["simulation"]
        assert result["progress"]["support"]["scope"]["observed"]["automatic"] == int(incident)
        assert len(ledger["links"]) == 2 * expected[0]
        assert len({link["run"] for link in ledger["links"]}) == expected[0]
        assert {link["reference"] for link in ledger["links"]} == {"O8", "F8"}
        assert all(link["slot"] != "C" for link in ledger["links"])
        assert call(query(c))["progress"]["account"] == ledger
        assert call(query(a, "resume"))["progress"]["account"] == ledger
        assert call(query(b, "resume"))["progress"]["account"] == ledger
        if incident:
            with pytest.raises(Failure, match="invalid_order"):
                owner.operate("world", review(result, "notice", "no_basis", notice="F8"))


def test_restart_requires_fresh_check_and_transferred_owner_receives_no_grant(tmp_path, kernel_path):
    root = tmp_path / "before"
    with Deployment(root, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        initial = permit(owner, call(submission("check")))
        pause(owner, "first_record")
        unknown = call(query(initial, "resume"))
        prior = unknown["progress"]["orders"]
        assert len(prior) == 1
        for n, role in enumerate(("dag", "world")):
            owner.stop(role, crash=True)
            owner.start(role)
            observed = call(query(initial))
            assert not observed["progress"]["allowed"]
            assert observed["progress"]["state"] == "recheck_required"
            assert not observed["progress"]["verified"]
            checked = call(query(initial, "resume"))
            assert checked["progress"]["state"] == "recheck_required"
            assert checked["progress"]["verified"]
            assert checked["progress"]["orders"] == prior
            assert checked["progress"]["account"]["summary"][1:3] == [0, 1]
            act(owner, review(checked, "recheck", f"retry{n}"))
            pause(owner, "first_record")
            resuming = call(query(initial, "resume"))
            assert resuming["progress"]["orders"] == prior
            assert resuming["progress"]["allowed"]
            assert (
                resuming["progress"]["decision"]["expires"]
                == unknown["progress"]["decision"]["expires"]
            )
        # The saved application can still be inspected after transfer, with no
        # inherited right to append the rest of the recording.
    backup(root, tmp_path / "image")
    destination = tmp_path / "after"
    relocate(root, tmp_path / "image", destination)
    with Deployment(destination, kernel_path, mode="distributed", diagnostics=True) as replacement:
        call = replacement.client().call
        for op in ("lookup", "resume", "trace"):
            archived = call(query(initial, op))
            status = validate(archived)
            assert status["state"] == "authority_changed"
            assert not status["allowed"] and status["orders"] == prior
            assert status["account"]["summary"][1:3] == [0, 1]
        with pytest.raises(Failure, match="recheck_required|authority_changed"):
            replacement.operate("world", review(archived, "recheck", "resurrect"))
        act(replacement, review(archived, "stop", "fence", scope="account"))
        stopped = call(query(initial, "resume"))
        assert stopped["progress"]["state"] == "withdrawn" and stopped["progress"]["complete"]
        act(replacement, review(stopped, "notice", "observed", notice="F8"))
        assert call(query(initial))["progress"]["account"]["summary"][1:3] == [1, 0]


def test_scoped_stops_and_unavailable_executor(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="distributed", diagnostics=True) as owner:
        call = owner.client().call
        a = permit(owner, call(submission("s1", "A")))
        b = permit(owner, call(submission("s2", "B")))
        other = submission("s3", "C")
        other["dag"]["account"] = "outside"
        c = permit(owner, call(other))
        pause(owner, "first_record")
        a = call(query(a, "resume"))
        b = call(query(b, "resume"))
        c = call(query(c, "resume"))
        owner.stop("dag", crash=True)
        stopped = act(owner, review(a, "stop", "desk_halt", scope="account"))
        assert set(stopped["pending"]) == {a["receipt"]["run"], b["receipt"]["run"]}
        assert stopped["balances"]["desk"]["summary"][2] == 2
        owner.start("dag")
        a = call(query(a, "resume"))
        status = validate(a)
        assert not status["allowed"]
        assert {e["slot"] for e in status["stops"] if e["pending"]} == {"B"}
        assert call(query(c))["progress"]["state"] == "recheck_required"
        b = call(query(b, "resume"))
        assert not any(e["pending"] for e in b["progress"]["stops"])
        assert b["progress"]["account"]["summary"][:3] == [2, 0, 2]
        scope = act(owner, review(c, "stop", "global", scope="world"))
        assert {d["account"] for d in scope["decisions"]} == {"desk", "outside"}
        assert scope["pending"] == [c["receipt"]["run"]]
        assert not call(query(c, "resume"))["progress"]["allowed"]


def test_lost_record_never_allows_implicit_reissue(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        candidate = call(submission("partial"))
        committed = permit(owner, candidate)
        pause(owner, "first_record")
        partial = call(query(committed, "resume"))
        assert len(partial["progress"]["orders"]) == 1
        owner.stop("world", crash=True)
        with closing(sqlite3.connect(tmp_path / "world/state.sqlite")) as db, db:
            db.execute("delete from recording_log where n=1")
        owner.start("world")
        for op in ("lookup", "resume"):
            status = call(query(partial, op))["progress"]
            assert status["state"] == "recovery_required" and not status["allowed"]
        assert (
            act(owner, review(partial, "stop", "stop_torn", scope="world"))["balances"]["desk"]["state"]
            == "recovery_required"
        )
        with closing(sqlite3.connect(tmp_path / "world/state.sqlite")) as db:
            assert db.execute("select count(*) from recording_log").fetchone()[0] == 1


def test_second_commit_cannot_overallocate_and_stop_does_not_return_obligations(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        west, east = DATA["activation_limits"]
        a = call(submission("first"))
        b = call(submission("second", "B"))
        act(owner, approval(a, "allow_a", maximum=west))
        act(owner, approval(b, "allow_b", maximum=east))
        a = call(query(a))
        b = call(query(b))
        initiate = review(b, "activate", "allocate_b")
        charges = []

        def collect():
            result = validate(call(query(b)))["account"]["allocation"]
            charges.append([result["charged"], result["available"]])
            assert sum(result["by_slot"].values()) == result["charged"]

        act(owner, review(a, "activate", "allocate_a"))
        collect()
        with pytest.raises(Failure, match=WANT["limit_rejection"]):
            owner.operate("world", initiate)
        assert call(query(b))["progress"]["state"] == "approved"
        collect()
        pause(owner, "first_record")
        a = call(query(a, "resume"))
        act(owner, review(a, "stop", "cancel_a", scope="strategy"))
        collect()
        pause(owner, None)
        a = call(query(a, "resume"))
        collect()
        act(owner, initiate)
        collect()
        act(owner, review(a, "notice", "late_A", notice="F8"))
        collect()
        assert charges == WANT["limit_path"]
        account = validate(call(query(b, "resume")))["account"]
        assert account["summary"] == WANT["normal"]
        assert account["allocation"]["by_slot"] == {"A": 2, "B": 6}


def test_account_stop_survives_damage_outside_its_scope(tmp_path, kernel_path):
    sample = DATA["scoped_damage"]
    expected = WANT["scoped_stop"]
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        pause(owner, "first_record")
        runs = {}
        damaged = []
        for slot, account, seal in sample["runs"]:
            body = submission("run_" + slot, slot)
            body["dag"]["account"] = account
            run = call(query(permit(owner, call(body)), "resume"))
            assert run["progress"]["allowed"] and not run["progress"]["complete"]
            runs[slot] = run
            if seal == "damaged":
                damaged.append(run["receipt"]["run"])
        with closing(sqlite3.connect(tmp_path / "world/state.sqlite")) as db, db:
            db.executemany("update campaigns set seal='bad' where run=?", [(key,) for key in damaged])
        result = act(owner, review(runs["A"], "stop", "scope_stop", scope="account"))
        assert sorted(d["slot"] for d in result["decisions"]) == expected["committed"]
        assert set(result["balances"]) == {sample["target"]}
        for slot in expected["committed"]:
            after = call(query(runs[slot], "resume"))["progress"]
            assert not after["allowed"] and after["orders"] == runs[slot]["progress"]["orders"]
        broken = call(query(runs["C"], "resume"))["progress"]
        assert broken["state"] == expected["damaged"] and not broken["allowed"]


def test_overlapping_stops_retain_cross_scope_acknowledgements(tmp_path, kernel_path):
    sample = DATA["overlapping_stops"]
    expected = WANT["overlapping_stops"]
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        runs = {}
        pause(owner, "first_record")
        for slot, account in sample["runs"]:
            body = submission("open_" + slot, slot)
            body["dag"]["account"] = account
            runs[slot] = call(query(permit(owner, call(body)), "resume"))

        def observe(slot, op="lookup"):
            return call(query(runs[slot], op))

        def pending(status):
            return sorted(e["slot"] for e in status["stops"] if e["pending"])

        slots = {r["receipt"]["run"]: slot for slot, r in runs.items()}
        groups = []
        deliveries = {}
        for i, (key, scope, slot) in enumerate(sample["requests"]):
            request = review(observe(slot), "stop", key, scope=scope)
            response = act(owner, request)
            groups.append((request, response))
            assert sorted(d["slot"] for d in response["decisions"]) == expected["selected"][i]
            assert (
                sorted(slots[run] for run in response["pending"]) == expected["pending_at_receipt"][i]
            )
            seen = observe("A")["progress"]
            assert sorted(e["slot"] for e in seen["stops"]) == expected["visible_from_A"][i]
            for entry in seen["stops"]:
                target = runs[entry["slot"]]
                assert entry["run"] == target["receipt"]["run"]
                assert entry["account"] == target["progress"]["binding"]["account"]
                assert entry["executor"] and entry["handoff"] == "operator"
                assert entry["status"] == ("awaiting_apply" if entry["pending"] else "acknowledged")
                assert entry["obligations"]["orders"] == [["O8", 1, False]]
                assert bool(entry["applied_ns"] and entry["reconciled_ns"]) == (not entry["pending"])
            if i == 0:
                stopped = observe("A", "resume")["progress"]
                original = stopped["trace"]["delivery"]
                stopped_at = stopped["stops"][0]["applied_ns"]
                released = stopped["account"]["allocation"]
            else:
                assert seen["trace"]["delivery"] == original
                assert seen["account"]["allocation"] == released
                assert pending(seen) == (["B"] if i == 1 else ["B", "C"])
            for d in response["decisions"]:
                assert d["goal"] == "stop" and not d["active"]
                assert d["target_version"] == deliveries.setdefault(d["run"], d["target_version"])

        owner.stop("world", crash=True)
        # Exercise an older journal with only the committed receipts. Rebuild
        # membership from their targets without changing delivery evidence.
        with closing(sqlite3.connect(tmp_path / "world/state.sqlite")) as db, db:
            assert db.execute("select count(*) from stop_members").fetchone()[0] == 7
            db.execute("drop table stop_members")
        owner.start("world")
        owner.stop("dag", crash=True)
        owner.start("dag")
        for request, receipt in groups:
            assert act(owner, request) == receipt
        a = observe("A", "resume")["progress"]
        assert a["trace"]["delivery"] == original and pending(a) == ["B", "C"]
        assert a["account"]["summary"][:3] == [2, 0, 2]
        assert {s["slot"]: s["requests"] for s in a["stops"]} == {
            "A": ["one", "desk_halt", "global", "repeat"],
            "B": ["desk_halt", "global"],
            "C": ["global"],
        }
        for slot, left in (("B", ["C"]), ("C", [])):
            stopped = observe(slot, "resume")["progress"]
            assert stopped["complete"] and not stopped["allowed"]
            assert stopped["orders"] == runs[slot]["progress"]["orders"]
            assert pending(observe("A")["progress"]) == left
        after = observe("A")["progress"]
        assert all(s["applied_ns"] for s in after["stops"])
        assert next(s["applied_ns"] for s in after["stops"] if s["slot"] == "A") == stopped_at
        with closing(sqlite3.connect(tmp_path / "dag/state.sqlite")) as db:
            actual = dict(
                db.execute("select run,count(*) from deliveries where goal='stop' group by run")
            )
        assert actual == {run: expected["deliveries_per_run"] for run in slots}

        with closing(sqlite3.connect(tmp_path / "world/state.sqlite")) as db, db:
            db.execute("update stop_members set seal='bad' where cause='desk_halt'")
        damaged = observe("B")["progress"]
        assert damaged["state"] == "recovery_required" and not damaged["allowed"]
        # C only shares the world stop. The damaged group did not include C.
        assert observe("C")["progress"]["state"] == "withdrawn"
        with pytest.raises(Failure, match="recovery_required"):
            owner.operate("world", groups[1][0])


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_operator_commit_recovery_and_secondary_membership(tmp_path, kernel_path, mode):
    from scripts.dispatch_cases import case

    sample, expected = case("campaign_consistency")
    damaged = expected["damaged"]

    def change(query, *args):
        with closing(sqlite3.connect(tmp_path / "world/state.sqlite")) as db, db:
            return db.execute(query, args).fetchall()

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        call = owner.client().call
        pause(owner, "first_record")
        a = call(submission("a", "A"))
        run = a["receipt"]["run"]
        decision = approval(a, "approve_a")
        for table in ["campaign_receipts", "reviews"]:
            change(f"create trigger lose before insert on {table} begin select raise(ignore); end")
            with pytest.raises(Failure, match=damaged):
                owner.operate("world", decision)
            change("drop trigger lose")
            assert change("select revision from campaigns where run=?", run) == [(1,)]
            assert not change("select * from reviews")
            assert not change("select * from campaign_receipts")
            assert validate(call(query(a)))["state"] == "candidate"

        receipt = act(owner, decision)
        approved = call(query(a))
        enable = review(approved, "activate", "enable_a")
        old = change("select * from campaign_receipts where id=?", decision["id"])[0]
        change("delete from campaign_receipts where id=?", decision["id"])
        owner.stop("world", crash=True)
        owner.start("world")
        outside = submission("outside", "Z")
        outside["dag"]["account"] = "separate"
        z = call(outside)
        for attempt in (decision, enable, approval(z, decision["id"])):
            with pytest.raises(Failure, match=damaged):
                owner.operate("world", attempt)
        p = call(query(a, "resume"))["progress"]
        assert p["state"] == damaged and not p["allowed"]
        assert not change("select * from assignments")
        assert not act(owner, review(z, "stop", "separate_stop", scope="account"))["trade"]
        change("insert into campaign_receipts values (?,?,?,?)", *old)
        assert act(owner, decision) == receipt
        with pytest.raises(Failure, match="request_conflict"):
            owner.operate("world", {**decision, "maximum": 1})
        with pytest.raises(Failure, match="recheck_required"):
            owner.operate("world", enable)
        assert not validate(call(query(a, "resume")))["allowed"]
        act(owner, enable)
        a = call(query(a, "resume"))
        b = call(query(permit(owner, call(submission("b", "B"))), "resume"))
        assert all(len(validate(row)["orders"]) == 1 for row in (a, b))

        first, second = sample["stops"]
        act(owner, review(a, "stop", "only_a", scope=first[0]))
        a = call(query(a, "resume"))
        both = review(a, "stop", "both", scope=second[0])
        response = act(owner, both)
        assert response["pending"] == [b["receipt"]["run"]]

        def pending():
            return [item["slot"] for item in call(query(a))["progress"]["stops"] if item["pending"]]

        assert pending() == expected["pending"]
        for table in ("stop_members", "operator_targets"):
            saved = change(f"select * from {table} where run=? and cause='both'", run)[0]
            change(f"delete from {table} where run=? and cause='both'", run)
            owner.stop("world", crash=True)
            owner.start("world")
            for who in (a, b):
                status = call(query(who))["progress"]
                assert status["state"] == damaged and not status["allowed"]
            with pytest.raises(Failure, match=damaged):
                owner.operate("world", both)
            assert call(query(z))["progress"]["state"] == "withdrawn"
            change(f"insert into {table} values ({','.join('?' for _ in saved)})", *saved)
            assert act(owner, both) == response and pending() == expected["pending"]
        pause(owner, None)
        stopped = call(query(b, "resume"))
        assert not pending()
        late = review(stopped, "notice", "late_b", notice=sample["notice"][1])
        assert act(owner, late)["notice_applied"]
        account = validate(call(query(b)))["account"]
        assert account["summary"][1:3] == [1, 1]
        assert account["ledger"]["book"][1] == 3
        assert (
            len(validate(call(query(b, "resume")))["orders"]) == 1 + expected["new_orders_on_retry"]
        )


@pytest.mark.parametrize("damage", ["omitted_member", "changed_request", "changed_outcome"])
def test_migration_keeps_old_version_on_unverified_receipt(tmp_path, kernel_path, damage):
    from types import SimpleNamespace
    from qmtl_runtime.journal import journal
    from qmtl_runtime.transport import decode, encode
    from scripts.dispatch_cases import case

    source, expected = case("operator_upgrade")
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        own = call(submission("old"))
        act(owner, approval(own, "old_approval"))
        act(owner, review(call(query(own)), "stop", "first", scope="strategy"))
        both = review(call(query(own)), "stop", "again", scope="account")
        act(owner, both)

    root = tmp_path / "world"
    with closing(sqlite3.connect(root / "state.sqlite")) as db, db:
        db.execute("drop table operator_targets")
        db.execute("update identity set schema_no=?", (source["schema"],))
        project = db.execute("select project from identity").fetchone()[0]
        if damage == "omitted_member":
            original = db.execute("select * from stop_members where cause='again'").fetchone()
            db.execute("delete from stop_members where cause='again'")
            restore = ("insert into stop_members values(?,?,?,?)", original)
        else:
            body, outcome = db.execute("select body,outcome from campaign_receipts where id='old_approval'").fetchone()
            request, answer = decode(body), decode(outcome)
            if damage == "changed_request":
                request["maximum"] += 1
            else:
                answer["decisions"][0]["expires"] += 1
            change = "update campaign_receipts set body=?,outcome=? where id='old_approval'"
            db.execute(change, (encode(request), encode(answer)))
            restore = (change, (body, outcome))
    settings = SimpleNamespace(role="world", root=root, project=project)
    with pytest.raises(Failure, match="recovery_required"), journal(settings):
        pytest.fail("opened a partially indexed journal")
    with closing(sqlite3.connect(root / "state.sqlite")) as db, db:
        assert db.execute("select schema_no from identity").fetchone()[0] == expected["on_error"]
        assert not db.execute("select 1 from sqlite_master where name='operator_targets'").fetchone()
        db.execute(*restore)
    for _ in range(2):
        with journal(settings) as db:
            assert db.execute("select schema_no from identity").fetchone()[0] == expected["final"][0]
            assert db.execute("select count(*) from operator_targets").fetchone()[0] == 3


@pytest.mark.parametrize("stop", [False, True])
def test_failed_recording_observes_the_latest_decision(tmp_path, kernel_path, engine, stop):
    # Run the DAG in process to vary just the last replay or the instant of a stop.
    with (
        Deployment(tmp_path, kernel_path, mode="pseudo-distributed") as owner,
        closing(sqlite3.connect(":memory:")) as db,
    ):
        db.row_factory = sqlite3.Row
        settings = replace(Settings.parse(owner.configuration("dag")), artifact=owner.build)
        campaigns = Campaigns(settings, db, engine)
        dag = submission("review-hold")["dag"]
        request = dict(
            op="campaign", operation="run", world="paper", subject="researcher",
            artifact=owner.build, run="review-hold", plan=parse(dag, engine).plan(),
            original_owner=True, accepted_ns=time.time_ns(), dag=dag,
        )

        def run(pause_at=None):
            return dict(
                receipt=dict(run=request["run"]), progress=campaigns.handle(request, pause_at)
            )

        act(owner, approval(run(), "grant"))
        act(owner, review(run(), "activate", "start"))
        ready = run("reconciled")
        assert ready["progress"]["allowed"] and not ready["progress"]["complete"]

        def final_replay(op, **params):
            result = engine(op, **params)
            if op == "strategyReplay":
                if stop:
                    act(owner, review(ready, "stop", "halt", scope="strategy"))
                else:
                    result["state"]["inventory"] = ["different"]
            return result

        campaigns.kernel = final_replay
        held = run()["progress"]
        assert held["orders"] == [] and not held["complete"] and not held["allowed"]
        if stop:
            assert (held["state"], held["stage"]) == ("withdrawn", "committed")
            assert held["decision"]["goal"] == "stop" and not held["decision"]["active"]
        else:
            assert (held["state"], held["stage"]) == ("different_result", "reconciled")
            assert held["decision"] == ready["progress"]["decision"]
            assert held["next"] == "Reconcile records and resume the original request."
        assert consistent("campaign", held)
        campaigns.kernel = engine
        restored = run()["progress"]
        assert restored["complete"] and consistent("campaign", restored)
        assert recording_failure(restored, "version_conflict") == restored
        assert len(restored["orders"]) == (0 if stop else 1)
        assert run()["progress"]["posted"] == restored["posted"]
