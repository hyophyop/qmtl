"""Check acceptance using the installed SDK and a disposable two-DAG project."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import json
import time

from .dispatch_cases import case
from .forecast_repair import connect

INPUT, EXPECTED = case("receipt_confirmation")
DAGS, _ = case(INPUT["source"])
_, SAMPLE = case(INPUT["prices"])


def swapped():
    dag = deepcopy(DAGS["analyze"])
    dag["output"]["spread"]["ports"] = INPUT["reversed"]
    return dag


BODY = json.dumps(swapped(), sort_keys=True, separators=(",", ":")).encode().hex()
FAULTS = {
    "skip_receipt": "before insert on receipts begin select raise(ignore); end",
    "skip_acceptance": "before insert on acceptance begin select raise(ignore); end",
    "change_build": "after insert on acceptance begin update acceptance set artifact='wrong' where run=new.run; end",
    "change_key": "after insert on receipts begin update receipts set request_id='other' where run=new.run; end",
    "swap_ports": f"after insert on receipts begin update receipts set dag=X'{BODY}' where run=new.run; end",
    "skip_binding": "before insert on receipt_bindings begin select raise(ignore); end",
    "abort_receipt": "before insert on acceptance begin select raise(abort,'failed'); end",
    "lose_time": "before update of durable_ns on acceptance begin select raise(ignore); end",
    "skip_custody": "before insert on simulation_owner begin select raise(ignore); end",
}


@contextmanager
def trigger(path, fault):
    with connect(path) as db:
        db.execute("create trigger interrupt_receipt " + FAULTS[fault])
        try:
            yield
        finally:
            db.execute("drop trigger interrupt_receipt")


def counts(project):
    with connect(project / "dag/state.sqlite") as dag, connect(project / "gateway/state.sqlite") as gw:
        return {
            "receipts": gw.execute("select count(*) from receipts").fetchone()[0],
            "proofs": gw.execute("select count(*) from acceptance").fetchone()[0],
            "bindings": gw.execute("select count(*) from receipt_bindings").fetchone()[0],
            "runs": dag.execute("select count(*) from runs").fetchone()[0],
        }


def check_failure(reply):
    error = {"code": reply["error"], "stage": reply["stage"]}
    assert error == EXPECTED["held"] and reply["next"]
    return error


@contextmanager
def damage(path, fault, run):
    table, field, value = {
        "change_body": ("receipts", "dag", bytes.fromhex(BODY)),
        "lose_binding": ("receipt_bindings", "seal", None),
        "lose_proof": ("acceptance", "artifact", None),
    }[fault]
    with connect(path) as db:
        (original,) = db.execute(f"select * from {table} where run=?", (run,)).fetchall()
        with db:
            if value is None:
                db.execute(f"delete from {table} where run=?", (run,))
            else:
                db.execute(f"update {table} set {field}=? where run=?", (value, run))
        try:
            yield
        finally:
            with db:
                db.execute(f"delete from {table} where run=?", (run,))
                db.execute(
                    f"insert into {table} values(" + ",".join("?" for _ in original) + ")", original
                )


def applied(project):
    with connect(project / "dag/state.sqlite") as db:
        return db.execute("select run,n,result from applied order by run,n").fetchall()


def settled(call, run):
    deadline = time.monotonic() + 15
    while True:
        observation = call("lookup", run=run)["progress"]
        if observation["complete"]:
            assert observation["ack"] == len(SAMPLE["applied"])
            return observation["results"]
        if time.monotonic() >= deadline:
            raise TimeoutError("receipt exercise did not finish")
        time.sleep(0.025)


def exercise(client, control, project):
    call = client.call
    # A local SDK starts its owner asynchronously. Wait for the service reply
    # before opening its journals, just as we do on the normal two-DAG path.
    ready = call("ready")
    assert ready["actions"]["publish"] == "ready" and not ready["trading"]
    path = project / "gateway/state.sqlite"
    errors = {}
    receipts = {}
    trials = {}
    held = EXPECTED["held"]["code"]
    for i, (name, faults) in enumerate(INPUT["faults"].items()):
        request = dict(request_id=name, dag=DAGS[name])
        before = counts(project)
        assert all(n == i for n in before.values())
        for fault in faults:
            with trigger(path, fault):
                errors[fault] = check_failure(call("submit", **request, expect=held))
            assert counts(project) == before
            call("lookup", request_id=name, expect="not_found")
        checks = [before]
        with trigger(path, "lose_time"):
            receipt = call("submit", **request)["receipt"]
        assert receipt["accepted"] and receipt["action"] == name
        receipts[name] = receipt
        checks.append(counts(project))
        assert call("resume", request_id=name)["receipt"] == receipt
        reordered = deepcopy(request)
        key = "output" if name == "publish" else "source"
        reordered["dag"][key]["tags"].reverse()
        assert call("submit", **reordered)["receipt"] == receipt
        checks.append(counts(project))
        control("crash", service="gateway")
        control("start", service="gateway")
        answer = call("trace", run=receipt["run"])
        assert answer["receipt"] == receipt
        evidence = answer["progress"]["trace"]["request"]
        assert evidence["run"] == receipt["run"] and evidence["accepted_ns"] > 0
        checks.append(counts(project))
        trials[name] = dict(
            run=receipt["run"],
            durable_ns=evidence["durable_ns"],
            counts={k: [row[k] - i for row in checks] for k in before},
        )
    run = receipts["analyze"]["run"]
    call("submit", request_id="analyze", dag=swapped(), expect=EXPECTED["reordered_ports"])
    original_rows = settled(call, run)
    before = counts(project)
    effects = applied(project)
    assert len(effects) == len(SAMPLE["applied"])
    damaged = {}
    for fault in INPUT["after_commit"]:
        if fault == "lose_time":
            continue
        with damage(path, fault, run):
            damaged[fault] = [
                check_failure(call("lookup", run=run, expect=held)),
                check_failure(call("resume", request_id="analyze", expect=held)),
                check_failure(call("submit", request_id="analyze", dag=DAGS["analyze"], expect=held)),
            ]
        assert counts(project) == before
        assert applied(project) == effects
    original = call("resume", request_id="analyze")
    assert original["receipt"] == receipts["analyze"]
    assert original["progress"]["results"] == original_rows
    changes = dict(
        extra_runs=counts(project)["runs"] - before["runs"],
        additional_effects=len(applied(project)) - len(effects),
    )
    result = dict(errors=errors, trials=trials, damage=damaged, rows=original_rows[:3], changes=changes)
    verify(result)
    return result


def verify(result):
    faults = INPUT["faults"]
    assert result["errors"] == {key: EXPECTED["held"] for group in faults.values() for key in group}
    assert result["damage"] == {
        key: [EXPECTED["held"]] * 3 for key in INPUT["after_commit"] if key != "lose_time"
    }
    assert set(result["trials"]) == set(faults)
    runs = set()
    for item in result["trials"].values():
        assert item["durable_ns"] is None and EXPECTED["accepted_without_time"]
        assert item["run"] and item["run"] not in runs
        runs.add(item["run"])
        assert item["counts"] == dict(
            dict.fromkeys(("receipts", "proofs", "bindings"), EXPECTED["new_receipt_counts"]),
            runs=EXPECTED["new_execution_counts"],
        )
    assert result["changes"] == EXPECTED["after_damage"]
    assert result["rows"] == [
        [n, value, SAMPLE["mean_numerators"][n - 1]]
        for n, value in enumerate(EXPECTED["first_spreads"], 1)
    ]
