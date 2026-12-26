"""Service upgrade rehearsal from M4–M7 or a preview journal. Requires the complete repository history."""

from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tempfile
from time import monotonic, monotonic_ns, sleep

BASELINES = {
    "M4": ("31d0532a3ed8647a9562b51bcfce3cab38d46f32", 2),
    "M5": ("276cfb1a03346feee1f628afe948bfa2067c6011", 3),
    "M6": ("b69f8f60875bac2e01b169100a133881ac3c5920", 4),
    "V5": ("b2cfeedcb7efde355c6133b972e3efcc0f0e5c96", 5),
    "V6": ("31697ff2b5304291f29f6c0d9687ea1fdc7da334", 6),
}
ROOT = Path(__file__).resolve().parents[1]
# The archived M7 report covers only BASELINES.
UPGRADES = {**BASELINES, "M7": ("fc497900a21e7e6b2b736f8ee44f324ef6ab45ac", 7)}


def read(*cmd, cwd=ROOT):
    return subprocess.check_output(cmd, cwd=cwd, text=True).strip()


def trace(owner):
    call = owner.client().call
    deadline = monotonic() + 15
    while monotonic() < deadline:
        result = call({"op": "trace", "request_id": "analyze"})
        if result["progress"]["trace"]["complete_evidence"]:
            return result
        sleep(0.05)
    raise TimeoutError("incomplete application or storage")


def schemas(root):
    result = {}
    for role in ("world", "events", "dag", "gateway"):
        path = (root / role / "state.sqlite").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(path, uri=True)) as db:
            result[role] = db.execute("select schema_no from identity").fetchone()[0]
    return result


def seed_study(call):
    from scripts.forecast_cases import training, decision, grading, primary_results

    expected = primary_results()
    accepted = {}
    ref = None
    for kind, create in (("fit", training), ("forecast", decision), ("grade", grading)):
        sample = create(ref) if ref else create()
        response = call(dict(op="submit", request_id="study-" + kind, world="research", dag=sample))
        assert response["progress"]["result"] == expected[kind]
        ref = response["progress"]["reference"]
        accepted[kind] = response
    return accepted


def verify_study(call, originals):
    from scripts.forecast_cases import primary_results

    expected = primary_results()
    assert set(originals) == set(expected)
    for kind, old in originals.items():
        for op in ("lookup", "resume", "trace"):
            reply = call(dict(op=op, run=old["receipt"]["run"]))
            assert reply["receipt"] == old["receipt"]
            status = reply["progress"]
            assert status["reference"] == old["progress"]["reference"]
            assert status["result"] == old["progress"]["result"] == expected[kind]
            assert not reply["grant"]["trade"] and status["orders"] == []
            if op == "trace":
                trail = status["trace"]
                assert trail["binding"]["artifact"] == old["receipt"]["artifact"]
                assert trail["current_artifact"] != old["receipt"]["artifact"]
    return dict(
        receipts=len(originals),
        matching_references=True,
        orders=0,
        rate=expected["forecast"]["score"]["rate"],
        error=expected["grade"]["brier"],
    )


def seed_obligations(owner, schema):
    if schema == 2:
        return {}
    # Imports here come from the archived client and its own fixed fixtures.
    from scripts.strategy_cases import DEFINITIONS, main_case

    call = owner.client().call
    owner.operate("dag", dict(op="hold_stage", stage="first_record"))
    body = dict(
        kind="simulate",
        strategy=DEFINITIONS["B1"],
        recording=main_case(),
        placement="local",
        latency="exploratory",
        artifact="current",
    )
    recording = call(dict(op="submit", request_id="in_flight", world="paper", dag=body))
    status = recording["progress"]
    assert len(status["orders"]) == status["rows"][-1]["reserved"] == 1 and not status["complete"]
    assert status["snapshot"] is None
    if schema == 3:
        return {"simulation": recording}
    from scripts.campaign_cases import query, review, submission
    from scripts.portfolio_cases import inspect_statement, statement_requests
    from time import time_ns

    def begin(slot):
        candidate = call(submission("desk_" + slot.lower(), slot))
        approval = review(candidate, "approve", "approve_" + slot, account="desk",
                          maximum=2, expires=time_ns() + 600_000_000_000)
        proof = owner.operate("world", approval)
        owner.operate("world", review(call(query(candidate)), "activate", "activate_" + slot))
        return call(query(candidate, "resume")), [approval, proof]

    campaign, approved = begin("A")
    assert campaign["progress"]["account"]["summary"][:3] == [1, 0, 1]
    assert campaign["progress"]["allowed"] and not campaign["progress"]["complete"]
    owner.operate("world", next(statement_requests()))
    statement = owner.operate("world", inspect_statement())
    prior = dict(simulation=recording, campaign=campaign, statement=statement)
    if schema >= 7:
        second, _ = begin("B")
        stop = review(second, "stop", "stop_B", scope="strategy")
        withdrawn = owner.operate("world", stop)
        prior.update(second=second, operator=[approved, [stop, withdrawn]])
    if schema >= 5:
        prior["study"] = seed_study(call)
    return prior


def verify_obligations(owner, originals):
    if not originals:
        return {}
    call = owner.client().call
    old = originals["simulation"]
    target = old["receipt"]["run"]
    for op in ("trace", "resume", "resume"):
        got = call(dict(op=op, run=target))
        assert got["receipt"] == old["receipt"]
        p = got["progress"]
        assert p["state"] == "artifact_mismatch" and not p["allowed"], p["state"]
        assert p["orders"] == old["progress"]["orders"] and p["rows"][-1]["reserved"] == 1
    withdraw = dict(
        op="submit", request_id="halt", world="paper", dag=dict(kind="withdraw", target=target)
    )
    halt = call(withdraw)
    assert call(withdraw) == halt
    held = call(dict(op="resume", run=target))["progress"]
    assert held["orders"] == old["progress"]["orders"] and held["rows"][-1]["reserved"] == 1
    assert halt["progress"]["complete"] and halt["progress"]["snapshot"]["reserved"] == 1
    assert not held["allowed"] and not halt["progress"]["allowed"] and not halt["progress"]["orders"]
    results = {
        "simulation": dict(
            receipt_matching=True,
            orders=len(p["orders"]),
            reserved=p["rows"][-1]["reserved"],
            before_withdrawal=p["state"],
            post_stop=held["state"],
            extra_commands=0,
        )
    }
    if "study" in originals:
        results["study"] = verify_study(call, originals["study"])
    if "campaign" not in originals:
        return results
    from scripts.campaign_cases import query, review
    from scripts.portfolio_cases import inspect_statement, statement_requests

    previous = originals["campaign"]
    slots = 2 if "second" in originals else 1
    for op in ("trace", "resume", "resume"):
        candidate = call(query(previous, op))
        state = candidate["progress"]
        assert candidate["receipt"] == previous["receipt"]
        assert state["proof"] == previous["progress"]["proof"] and not state["allowed"]
        assert state["state"] == "artifact_mismatch", state["state"]
        assert state["account"]["summary"][:3] == [slots, 0, slots]
    if "second" in originals:
        for body, receipt in originals["operator"]:
            assert owner.operate("world", body) == receipt
        second = originals["second"]
        before = call(query(second, "trace"))["progress"]
        assert not before["allowed"] and before["orders"] == second["progress"]["orders"]
        assert before["stops"][0]["requests"] == ["stop_B"] and before["stops"][0]["pending"]
        mark = state["account"]["valuation_source"]
        results["operator"] = dict(
            receipts=[body["id"] for body, _ in originals["operator"]],
            position=[mark["seq"], mark["at_ms"], state["account"]["ledger"]["valuation"] // 100],
            allowed=state["allowed"] or before["allowed"],
            reservations=[state["account"]["summary"][2]],
        )
    request = review(candidate, "stop", "stop_A", scope="account")
    ack = owner.operate("world", request)
    assert ack == owner.operate("world", request)
    stopped = call(query(previous, "resume"))
    assert stopped["progress"]["state"] == "withdrawn" and stopped["progress"]["complete"]
    assert stopped["progress"]["account"]["summary"][:3] == [slots, 0, slots]
    if "second" in originals:
        stopped = call(query(second, "resume"))
        assert stopped["progress"]["complete"] and not stopped["progress"]["allowed"]
        assert stopped["progress"]["orders"] == second["progress"]["orders"]
        results["operator"]["reservations"].append(stopped["progress"]["account"]["summary"][2])
    late = review(stopped, "notice", "late_fill", notice="F8")
    recorded = owner.operate("world", late)
    assert owner.operate("world", late) == recorded
    final = call(query(previous, "trace"))["progress"]
    assert final["account"]["summary"][:3] == [slots, 1, slots-1] and not final["allowed"]
    assert final["orders"] == previous["progress"]["orders"]
    if "second" in originals:
        assert final["account"] == call(query(second, "trace"))["progress"]["account"]
        assert not any(entry["pending"] for entry in final["stops"])
        results["operator"]["reservations"].append(final["account"]["summary"][2])
    original = owner.operate("world", inspect_statement())
    assert original == originals["statement"]
    initial, correction = statement_requests()
    assert owner.operate("world", initial)["receipt"] == original["receipt"]
    owner.operate("world", correction)
    latest = owner.operate("world", inspect_statement())
    assert latest["receipt"]["previous"] == original["head"]
    assert latest["ledger"]["differences"][-1]["delta"] == [0] * 5
    assert latest["ledger"]["outstanding"] == {"U0": 1} and not latest["ledger"]["can_reserve"]
    results["campaign"] = dict(
        receipt_matching=True,
        proof_matching=True,
        initial=state["state"],
        after_stop=stopped["progress"]["account"]["summary"],
        after_late_notice=final["account"]["summary"],
        extra_commands=0,
    )
    results["statement"] = dict(
        first_batch_matching=True,
        revision=latest["receipt"]["revision"],
        unassigned=latest["ledger"]["outstanding"],
        can_reserve=False,
    )
    return results


def old_process(root, exe, op, expected):
    from qmtl_runtime.deployment import Deployment
    from qmtl_runtime.transport import Failure
    from qmtl_runtime.journal import SCHEMA

    assert SCHEMA == expected
    if op == "seed":
        dags = json.loads((Path.cwd() / "contracts/fixtures/data_dag.json").read_bytes())["input"]
        with Deployment(root, exe, mode="pseudo-distributed", diagnostics=SCHEMA >= 3) as owner:
            for key in ("publish", "analyze"):
                owner.client().call(dict(op="submit", request_id=key, world="research", dag=dags[key]))
            revoked = owner.operate("world", dict(op="permission", subject="observer", read=False))
            return {
                "data": trace(owner),
                "obligations": seed_obligations(owner, SCHEMA),
                "revoked": revoked,
            }
    try:
        with Deployment(root, exe, mode="pseudo-distributed"):
            raise AssertionError("rollback reopened a migrated journal")
    except Failure as failure:
        assert failure.code == "configuration_mismatch"
        return {"reason": failure.code, "stage": failure.stage}


def legacy(source, base):
    source.mkdir()
    export = subprocess.check_output(
        [
            "git",
            "archive",
            base,
            "scripts",
            "contracts/fixtures",
            "python",
            "core",
            "app",
            "test",
            "qmtl-core.cabal",
            "cabal.project",
            "cabal.project.freeze",
        ],
        cwd=ROOT,
    )
    subprocess.run(["tar", "-x", "-f", "-"], cwd=source, input=export, check=True)
    subprocess.run(
        ["cabal", "build", "--offline", "exe:qmtl-kernel"], cwd=source, stdout=sys.stderr, check=True
    )
    return Path(read("cabal", "list-bin", "exe:qmtl-kernel", cwd=source))


def verify_permission(active, revoked):
    from qmtl_runtime.transport import Failure
    from scripts.dispatch_cases import case

    data, expected = case("read_permission")
    subject = data["other"]
    probe = dict(op="admit", subject=subject, action="lookup", world="research")
    world = active._channel("world")
    try:
        world.call(probe)
        raise AssertionError("revocation lost on upgrade")
    except Failure as failure:
        assert failure.code == expected["denied"]
        denied = failure.code
    command = dict(op="permission", subject=subject)
    same = active.operate("world", dict(command, read=False))
    assert same == revoked and [same["read"], same["version"]] == expected["after_change"][1]
    restored = active.operate("world", dict(command, read=True))
    granted = world.call(probe)
    assert [granted["read"], granted["version"]] == expected["after_change"][-1]
    assert restored == {key: granted[key] for key in restored} and not granted["trade"]
    return dict(revoked=revoked, repeated=same, denied=denied, restored=restored)


def verify_build(active, old, previous):
    """Check the actual old runtime identity independently of binary reproducibility."""
    from qmtl_runtime.artifact import artifact
    from qmtl_runtime.transport import Failure

    channel = active._channel("world")
    assert previous != active.build
    try:
        replace(channel, artifact=previous).call({"op": "health"})
        raise AssertionError("older runtime accepted")
    except Failure as error:
        assert (error.code, error.stage) == ("configuration_mismatch", "artifact")
        mixed = {"code": error.code, "stage": error.stage}

    # Rebuilding unchanged Haskell can give the same kernel across two
    # different Python service generations. Test that as a positive control.
    current = active.kernel
    alternate = artifact(old)
    active.stop("world")
    active.kernel = old
    if alternate == active.build:
        assert old.read_bytes() == current.read_bytes()
        active.start("world")
        assert channel.call({"op": "health"})["artifact"] == active.build
        active.stop("world")
        outcome = "identical"
    else:
        try:
            active.start("world")
            raise AssertionError("mixed build accepted")
        except Failure as error:
            assert {"code": error.code, "stage": error.stage} == mixed
        outcome = "refused"
    active.kernel = current
    active.start("world")
    assert channel.call({"op": "health"})["artifact"] == active.build
    return mixed, dict(artifact=alternate, result=outcome)


def check(directory, path, stage="M4"):
    from qmtl_runtime.deployment import Deployment
    from qmtl_runtime.journal import SCHEMA
    from qmtl_runtime.transport import Failure

    base, expected = UPGRADES[stage]
    if SCHEMA <= expected:
        raise ValueError("The target must use a newer journal schema")
    source = directory / stage
    old = legacy(source, base)
    project = directory / "runs"

    def old_client(action):
        output = subprocess.check_output(
            [
                sys.executable,
                "-P",
                Path(__file__).resolve(),
                "--from-stage",
                stage,
                "--legacy",
                action,
                "--project",
                project,
                "--kernel",
                old,
            ],
            cwd=source,
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join((str(source / "python"), str(source))),
                "QMTL_KERNEL": str(old),
            },
        )
        return json.loads(output)

    def elapsed(ns):
        return (monotonic_ns() - ns) // 1000

    baseline = old_client("seed")
    initial = baseline["data"]
    before = schemas(project)
    assert set(before.values()) == {expected}

    class StopAfterEvents(Deployment):
        def start(self, role):
            if role == "dag":
                raise Failure("cancelled", stage="cut")
            super().start(role)

    start = monotonic_ns()
    try:
        with StopAfterEvents(project, path, mode="distributed"):
            raise AssertionError("missed migration cut")
    except Failure as failure:
        assert failure.code == "cancelled" and failure.stage == "cut"
    delay = elapsed(start)
    middle = schemas(project)
    assert middle == {"world": SCHEMA, "events": SCHEMA, "dag": expected, "gateway": expected}
    partial_rollback = old_client("refuse")
    assert schemas(project) == middle
    start = monotonic_ns()
    with Deployment(project, path, mode="distributed", diagnostics=True) as active:
        after = trace(active)
        restored = elapsed(start)
        left, right = [a["progress"]["trace"] for a in (initial, after)]
        assert initial["receipt"] == after["receipt"]
        assert left["events"] == right["events"]
        assert left["current_artifact"] != right["current_artifact"]
        assert right["applied"] == right["ack"] == 20
        assert not active.client().call(dict(op="ready"))["trading"]
        holds = verify_obligations(active, baseline["obligations"])
        mixed, replacement = verify_build(active, old, left["current_artifact"])
        permission = verify_permission(active, baseline["revoked"])
        assert trace(active)["receipt"] == initial["receipt"]
    final = schemas(project)
    assert set(final.values()) == {SCHEMA}
    rollback = old_client("refuse")
    assert schemas(project) == final
    return dict(
        baseline=base,
        origin=stage,
        obligations=holds,
        revision=read("git", "rev-parse", "HEAD", cwd=ROOT),
        platform=platform.platform(),
        baseline_kernel=sha256(old.read_bytes()).hexdigest(),
        kernel=sha256(path.read_bytes()).hexdigest(),
        old_artifact=left["current_artifact"],
        new_artifact=right["current_artifact"],
        before=before,
        partial=middle,
        final=final,
        partial_rollback=partial_rollback,
        rollback=rollback,
        mixed_build=mixed,
        kernel_replacement=replacement,
        permission=permission,
        receipt_matching=True,
        history_matching=True,
        applied=right["applied"],
        ack=right["ack"],
        interrupted_after_us=delay,
        restored_us=restored,
        generations=[left["generation"], right["generation"]],
        trade=False,
    )


def main():
    if not __debug__:
        raise RuntimeError("rehearsal requires assertions")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--from-stage", choices=tuple(UPGRADES), default="M4")
    p.add_argument("--legacy", choices=["seed", "refuse"])
    p.add_argument("--project", type=Path)
    p.add_argument("--kernel", type=Path)
    options = p.parse_args()
    if options.legacy:
        print(
            json.dumps(
                old_process(
                    options.project, options.kernel, options.legacy, UPGRADES[options.from_stage][1]
                )
            )
        )
    else:
        path = options.kernel or Path(os.environ["QMTL_KERNEL"])
        with tempfile.TemporaryDirectory() as folder:
            print(
                json.dumps(
                    check(Path(folder).resolve(), path, options.from_stage), sort_keys=True, indent=2
                )
            )


if __name__ == "__main__":
    main()
