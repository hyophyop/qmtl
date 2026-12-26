"""Inject silent gaps independently of normal SQLite errors on the first-run path."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

import pytest

from qmtl_runtime.deployment import Deployment
from qmtl_runtime.transport import Failure, encode

CASE = json.loads(Path("contracts/fixtures/application_checkpoint.json").read_bytes())
SAMPLE, WANT = CASE["input"], CASE["expected"]


def wait(call, name, until):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        progress = call(dict(op="lookup", request_id=name))["progress"]
        if until(progress):
            return progress
        time.sleep(0.04)
    raise AssertionError((name, progress["state"]))


def check_rejected(call, request):
    for op in ["submit", *SAMPLE["operations"]]:
        if op == "trace":
            with pytest.raises(Failure, match=WANT["incomplete"]):
                call(dict(op=op, request_id=request["request_id"]))
            continue
        body = request if op == "submit" else dict(op=op, request_id=request["request_id"])
        progress = call(body)["progress"]
        assert progress["state"] == WANT["incomplete"] and not progress["complete"]


@pytest.mark.parametrize("mode", SAMPLE["modes"])
def test_readback_before_ack_and_cached_completion(tmp_path, kernel_path, examples, mode):
    dags, expected = examples

    def sql(role, query, *values):
        with closing(sqlite3.connect(tmp_path / role / "state.sqlite")) as db, db:
            return db.execute(query, values).fetchall()

    def request(name, kind="analyze"):
        return dict(op="submit", request_id=name, world="research", dag=dags["input"][kind])

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        call = owner.client().call
        call(request("p", "publish"))
        wait(call, "p", lambda row: row.get("contiguous", 0) >= 13)
        call(request("control"))
        wait(call, "control", lambda row: row["complete"])
        wait(call, "p", lambda row: row["complete"])
        omissions = [
            f"before insert on applied when new.n={n} begin select raise(ignore); end"
            for n in SAMPLE["absent"]
        ]
        alteration = f"""after insert on applied when new.n={SAMPLE["altered"]} begin
            update applied set result=x'5b5d' where run=new.run and n=new.n; end"""
        for i, trigger in enumerate(
            [
                *omissions,
                alteration,
                """after update of applied_ns on observations when new.n=20 begin
                    delete from applied where run=new.run and n=new.n; end""",
                "before update of ack on subscriptions begin select raise(ignore); end",
            ]
        ):
            role = "events" if "subscriptions" in trigger else "dag"
            sql(role, f"create trigger drop_result {trigger}")
            name = f"bad{i}"
            reply = call(request(name))
            run = reply["receipt"]["run"]
            assert reply["progress"]["state"] == WANT["incomplete"]
            assert sql("events", "select ack from subscriptions where run=?", run) == [
                (WANT["ack_on_failed_batch"],)
            ]
            assert sql("dag", "select count(*) from applied where run=?", run) == [
                (0 if role == "dag" and "observations" not in trigger else WANT["effects"],)
            ]
            sql(role, "drop trigger drop_result")
            retry = call(dict(op="resume", run=run))
            assert retry["receipt"] == reply["receipt"]
            result = wait(call, name, lambda row: row["complete"])
            assert [result["ack"], result["contiguous"]] == WANT["successful_retry"]
            assert [r[1] for r in result["results"]] == expected["expected"]["spread_ticks"]
            assert sum(r[2] is not None for r in result["results"]) == WANT["averages"]

        # The final run committed all effects before a failed ACK. Redelivery preserves them.
        saved = sql("dag", "select n,result from applied where run=? order by n", run)
        assert len(saved) - len(set(saved)) == WANT["duplicate_effects"]
        assert len(saved) == WANT["effects"]
        mutations = {
            "omit": ("delete from applied where run=? and n=?", saved[-1]),
            "replace": ("update applied set result=x'5b5d' where run=? and n=?", saved[14]),
            "renumber": ("update applied set n=21 where run=? and n=?", saved[11]),
        }
        for fault in SAMPLE["after_commit"]:
            statement, (n, raw) = mutations[fault]
            sql("dag", statement, run, n)
            check_rejected(call, request(name))
            owner.stop("dag", crash=True)
            owner.start("dag")
            check_rejected(call, request(name))
            assert call(dict(op="lookup", request_id="control"))["progress"]["complete"]
            if fault == "renumber":
                sql("dag", "delete from applied where run=? and n=21", run)
            sql("dag", "insert or replace into applied values (?,?,?)", run, n, raw)
            assert call(dict(op="resume", run=run))["progress"] == result

        sql("events", "update subscriptions set ack=ack-1 where run=?", run)
        check_rejected(call, request(name))
        sql("events", "update subscriptions set ack=? where run=?", result["ack"], run)
        sql("dag", "update observations set applied_ns=null where run=? and n=1", run)
        proof = call(dict(op="trace", run=run))["progress"]
        assert proof["complete"] and not proof["trace"]["complete_evidence"]
        assert proof["trace"]["events"][0]["applied_ns"] is None
        assert [raw for _, raw in saved] == [encode(row) for row in result["results"]]
