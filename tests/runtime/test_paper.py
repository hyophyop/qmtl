"""Application-level recovery through running Gateway, WorldService and DAG Manager."""

from copy import deepcopy
import json
import sqlite3
from contextlib import closing
import pytest

from qmtl_runtime.deployment import Deployment
from qmtl_runtime.transport import Failure
from qmtl_runtime.snapshots import backup, relocate
from scripts.receipt_checks import trigger
from scripts.strategy_cases import DEFINITIONS, EXPECTED, FIXTURES, assert_replay, main_case

CONTRACT = json.loads((FIXTURES / "recording_service.json").read_bytes())
DATA, WANT = CONTRACT["input"], CONTRACT["expected"]


def submission(request_id, kind="simulate", placement="local"):
    return dict(
        op="submit",
        request_id=request_id,
        world=DATA["world"],
        dag=dict(
            kind=kind,
            strategy=deepcopy(DEFINITIONS[DATA["definition"]]),
            recording=main_case(),
            placement=placement,
            latency="exploratory",
            artifact="current",
        ),
    )


def stop_at(owner, name):
    role = "gateway" if name == "accepted" else "dag"
    owner.operate(role, dict(op="hold_stage", stage=name))
    return role


def withdraw(call, run, req):
    return call(dict(op="submit", world="paper", request_id=req, dag=dict(kind="withdraw", target=run)))


def assert_run(result):
    progress = result["progress"]
    assert progress["complete"] and progress["stage"] == "reconciled"
    assert not progress["trading"] and result["grant"]["trade"] is False
    assert result["grant"]["domain"] == "recording"
    assert_replay({"state": progress["snapshot"], "rows": progress["rows"]}, EXPECTED["minimum_5"])
    return progress


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_activation_stops_and_immutable_receipts(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        call = owner.client().call
        assert call(dict(op="ready"))["recording"]["available"] is True
        for i, stop in enumerate(DATA["stops"]):
            role = stop_at(owner, stop)
            request = submission(stop, placement=DATA["placements"][i % 2])
            response = call(request)
            partial = response["progress"]
            assert partial["stage"] == WANT["stages"][i], partial
            assert len(partial["orders"]) == WANT["commands_at_stop"][i]
            owner.stop(role, crash=True)
            owner.start(role)
            lookup = call(dict(op="lookup", request_id=stop))
            assert lookup["progress"] == partial and lookup["receipt"] == response["receipt"]
            complete = call(dict(op="resume", run=response["receipt"]["run"]))
            assert complete["receipt"] == response["receipt"]
            progress = assert_run(complete)
            assert len(progress["orders"]) == WANT["commands_after_retry"][i]
            assert call(request) == complete
            assert (
                call(dict(op="trace", request_id=stop))["progress"]["trace"]["request"]["artifact"]
                == owner.build
            )
        before = call(submission("reconciled"))
        target = before["receipt"]["run"]
        withdrawal = withdraw(call, target, "halt")
        assert withdraw(call, target, "halt") == withdrawal
        halted = withdrawal["progress"]
        assert halted["stage"] == WANT["withdrawal"]["stage"]
        assert halted["current_version"] == WANT["withdrawal"]["version"]
        assert halted["allowed"] == WANT["withdrawal"]["allowed"]
        assert len(halted["orders"]) == WANT["withdrawal"]["extra_commands"]
        owner.stop("world", crash=True)
        owner.start("world")
        late = call(submission("reconciled"))
        assert late["receipt"] == before["receipt"] and not late["progress"]["allowed"]
        assert late["progress"]["orders"] == before["progress"]["orders"]
        owner.operate("world", dict(op="permission", subject="researcher", read=False))
        with pytest.raises(Failure, match="read_revoked"):
            call(dict(op="lookup", run=target))
        owner.operate("world", dict(op="permission", subject="researcher", read=True))
        assert not call(dict(op="lookup", run=target))["progress"]["allowed"]


def test_retry_scope_rejections_and_placement(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="distributed", diagnostics=True) as owner:
        call = owner.client().call
        base = submission(DATA["request_id"])
        result = call(base)
        expected = assert_run(result)
        assert expected["orders"] == EXPECTED["minimum_5"]["commands"]
        for retry, want in zip(DATA["retries"], WANT["retries"], strict=True):
            variant = deepcopy(base)
            pack = variant["dag"]
            if retry == "reversed_ports":
                pack["strategy"]["ports"].reverse()
            if retry == "different_minimum":
                pack["strategy"]["decision"]["minimum"] += 1
            if retry == "different_input":
                pack["recording"]["events"][-2]["ask"] += 1
            if retry == "different_plan":
                pack["placement"] = "worker"
            if retry == "different_action":
                pack["kind"] = "evaluate"
            if want == "same":
                assert call(variant) == result
            else:
                with pytest.raises(Failure, match=want):
                    call(variant)
        for kind in DATA["actions"]:
            for placement in DATA["placements"]:
                outcome = call(submission(kind + placement, kind, placement))
                assert outcome["receipt"]["graph"] == result["receipt"]["graph"]
                progress = assert_run(outcome)
                assert progress["rows"] == expected["rows"]
                assert progress["execution"]["placement"] == placement
                assert progress["execution"]["writer"][2] == outcome["receipt"]["run"]
                assert bool(progress["orders"]) == (kind == "simulate")
                assert bool(progress["hypothetical"]) == (kind == "evaluate")
        for (key, value), want in zip(DATA["invalid"], WANT["invalid"], strict=True):
            bad = submission("bad")
            if key == "world":
                bad[key] = value
            elif key == "schema":
                bad["dag"]["recording"][key] = value
            else:
                bad["dag"][key] = value
            with pytest.raises(Failure, match=want):
                call(bad)
            with pytest.raises(Failure, match="not_found"):
                call(dict(op="lookup", request_id="bad"))
        # Loss after a committed effect is not an invitation to send a second command.
        owner.operate("gateway", dict(op="lose_response", request_id="lost"))
        with pytest.raises(Failure, match="connection_failed"):
            call(submission("lost"))
        original = call(dict(op="lookup", request_id="lost"))
        after = call(submission("lost"))
        assert original["receipt"] == after["receipt"]
        assert original["progress"]["orders"] == after["progress"]["orders"] == expected["orders"]


def test_pending_withdrawal_and_lost_evidence(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        for n, phase in enumerate(["accepted", "committed", "first_record"]):
            service = stop_at(owner, phase)
            initial = call(submission(phase))
            owner.operate(service, dict(op="hold_stage", stage=None))
            halted = withdraw(call, initial["receipt"]["run"], "halt" + str(n))
            assert halted["progress"]["stage"] == "reconciled"
            assert halted["progress"]["snapshot"]["reserved"] == int(phase == "first_record")
            delayed = call(submission(phase))["progress"]
            assert delayed["state"] == "withdrawn" and not delayed["allowed"]
            assert delayed["orders"] == initial["progress"]["orders"]
        stop_at(owner, "first_record")
        runs = {k: call(submission(k))["receipt"]["run"] for k in ("torn", "missing")}
        owner.stop("dag", crash=True)
        with closing(sqlite3.connect(tmp_path / "dag/state.sqlite")) as db, db:
            for k, run in runs.items():
                db.execute("delete from paper_commands where run=?", (run,))
                if k == "missing":
                    db.execute("delete from paper_frames where run=?", (run,))
        owner.start("dag")
        for k in ["torn", "missing"]:
            result = call(submission(k))["progress"]
            assert result["state"] == "recovery_required" and result["orders"] == []


def test_new_owner_has_history_and_obligations_without_prior_execution_grants(tmp_path, kernel_path):
    root = tmp_path / "source"
    old = {}
    with Deployment(root, kernel_path, mode="pseudo-distributed", diagnostics=True) as original:
        for key in DATA["stops"]:
            role = stop_at(original, key)
            old[key] = original.client().call(submission(key))
            original.operate(role, dict(op="hold_stage", stage=None))
        # Stable custody across a service restart is covered by the regular
        # recovery trial. Move the same durable prefix to a new authority here.
    checkpoint = tmp_path / "check"
    destination = tmp_path / "moved"
    backup(root, checkpoint)
    relocate(root, checkpoint, destination)
    expected = WANT["after_relocation"]
    with Deployment(destination, kernel_path, mode="distributed") as replacement:
        call = replacement.client().call
        for i, (key, before) in enumerate(old.items()):
            run = before["receipt"]["run"]
            for req in [dict(op="lookup", run=run), dict(op="resume", request_id=key), submission(key)]:
                after = call(req)
                assert before["receipt"] == after["receipt"]
                status = after["progress"]
                assert status["state"] == expected["state"][i], (key, req["op"], status)
                assert (
                    status["allowed"] == expected["allowed"][i]
                    and status["trading"] == expected["trade"]
                )
                assert status.get("rows") == before["progress"].get("rows")
                assert status["orders"] == before["progress"]["orders"]
                assert len(status["orders"]) == expected["commands"][i]
            halted = withdraw(call, run, "halt_" + key)
            assert halted["progress"]["complete"]
            assert halted["progress"]["snapshot"]["reserved"] == expected["retained_at_withdrawal"][i]
        fresh = call(submission("fresh"))
        assert len(assert_run(fresh)["orders"]) == expected["new_commands"]
    with Deployment(destination, kernel_path, mode="distributed") as restart:
        current = restart.client().call(dict(op="lookup", request_id="fresh"))
        assert current["progress"]["allowed"] and current["receipt"] == fresh["receipt"]
        assert not restart.client().call(submission("first_record"))["progress"]["allowed"]


def test_missing_grant_or_custody_cannot_restart_simulation(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="distributed", diagnostics=True) as owner:
        call = owner.client().call
        stop_at(owner, "accepted")
        with trigger(tmp_path / "gateway/state.sqlite", "skip_custody"):
            with pytest.raises(Failure, match="receipt / recovery_required"):
                call(submission("pending"))
        with pytest.raises(Failure, match="not_found"):
            call(dict(op="lookup", request_id="pending"))
        pending = call(submission("pending"))
        owner.operate("gateway", dict(op="hold_stage", stage=None))
        stop_at(owner, "first_record")
        before = {k: call(submission(k)) for k in ["decision", "custody"]}
        owner.operate("dag", dict(op="hold_stage", stage=None))
        for role, table, column, response in [
            ("gateway", "simulation_owner", "run", pending),
            ("world", "simulation_decision_owner", "request_run", before["custody"]),
            ("world", "paper_authority", "request_run", before["decision"]),
        ]:
            owner.stop(role, crash=True)
            with closing(sqlite3.connect(tmp_path / role / "state.sqlite")) as db, db:
                db.execute(f"delete from {table} where {column}=?", (response["receipt"]["run"],))
            owner.start(role)
        for k in ["pending", "custody", "decision"]:
            for q in [dict(op="lookup", request_id=k), dict(op="resume", request_id=k), submission(k)]:
                status = call(q)["progress"]
                assert not status["allowed"]
                if k == "decision":
                    assert status["state"] == "recovery_required"
                else:
                    assert status["state"] == "authority_changed"
                    assert (
                        status["orders"]
                        == (before[k] if k in before else pending)["progress"]["orders"]
                    )
            if k == "custody":
                after = withdraw(call, before[k]["receipt"]["run"], "withdraw_custody")
                assert after["progress"]["snapshot"]["reserved"] == 1
                assert call(submission(k))["progress"]["state"] == "withdrawn"
        assert_run(call(submission("new")))
