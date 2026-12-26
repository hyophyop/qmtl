"""Inject incomplete writes only in disposable installation projects."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .dispatch_cases import case, config, prepared, record, request, send
from .forecast_cases import digest, primary_results, training
from .forecast_repair import connect

DATA, EXPECTED = case("confirmation_failures")
TRIAL = DATA["study"]
POINT = TRIAL["point"]
TRIGGERS = {
    "skip_entry": "before insert on entries begin select raise(ignore); end",
    "skip_position": "before update on metadata begin select raise(ignore); end",
    "lose_entry": "after update on metadata begin delete from entries where n=new.n; end",
    "change_effect": "after insert on entries begin update entries set dispatch=X'6e756c6c' where n=new.n; end",
    "skip_result": "before insert on research_runs begin select raise(ignore); end",
    "skip_point": f"before insert on research_rows when new.seq={POINT} begin select raise(ignore); end",
    "change_outcome": "after insert on research_runs begin update research_runs set outcome=X'7b7d' where run=new.run; end",
    "change_point": f"after insert on research_rows when new.seq={POINT} begin update research_rows set digest='changed' where rowid=new.rowid; end",
    "skip_confirmation": "before insert on research_reports begin select raise(ignore); end",
    "change_confirmation": "after insert on research_reports begin update research_reports set digest='changed' where run=new.run; end",
}


@contextmanager
def partial_write(database, statement):
    with connect(database) as db:
        db.execute("create trigger incomplete_write " + statement)
        try:
            yield
        finally:
            db.execute("drop trigger incomplete_write")


def recording(kernel, fault):
    from qmtl_runtime.dispatch import Journal
    from qmtl_runtime.transport import Failure

    sample, _ = case(DATA["recording"]["source"])
    order = request(sample["order"], sample["quantity"])
    observations = []

    def attempt(owner):
        try:
            result = owner.apply("consume", send(order))
        except Failure as error:
            assert error.code == EXPECTED["held"] and not observations
            sent = 0
        else:
            assert observations, f"{fault}: unconfirmed result returned"
            sent = int(result.outbound is not None)
            assert result.duplicate == (len(observations) > 1)
        with connect(path) as db:
            (position,) = db.execute("select n from metadata").fetchone()
            frames = db.execute("select frame from entries order by n").fetchall()
            observations.append(
                dict(
                    entries=len(frames),
                    position=position,
                    reserved=json.loads(frames[-1][0])["reserved"],
                    sent=sent,
                )
            )

    with TemporaryDirectory() as folder:
        path = Path(folder) / "journal"
        with Journal(path, kernel, config(limit=sample["limit"]), create=True) as owner:
            record(owner, prepared(order))
            with partial_write(path, TRIGGERS[fault]):
                attempt(owner)
            attempt(owner)
            attempt(owner)
        with Journal(path, kernel, config(limit=sample["limit"])) as owner:
            attempt(owner)
    return observations


def verify_recording(result, artifact):
    assert result["artifact"] == artifact
    assert list(sorted(result["trials"])) == sorted(DATA["recording"]["faults"])
    for rows in result["trials"].values():
        assert columns(rows) == EXPECTED["recording"]


def columns(rows):
    return {key: [row[key] for row in rows] for key in rows[0]}


def observed(project, series, reply):
    receipt = reply["receipt"]
    run = receipt["run"]
    p = reply["progress"]
    assert receipt["request_id"] == series and receipt["accepted"]
    assert not p["orders"] and p["trading"] is False
    if p["complete"]:
        assert p["result"] == primary_results()["fit"]
        assert p["reference"]["run"] == run
    else:
        assert p["state"] == EXPECTED["held"] and p["stage"] and p["next"]
        assert "reference" not in p and "result" not in p
    with (
        connect(project / "gateway/state.sqlite") as gateway,
        connect(project / "dag/state.sqlite") as dag,
    ):
        receipts = gateway.execute("select run from receipts where request_id=?", (series,)).fetchall()
        assert receipts == [(run,)]
        confirmations = gateway.execute(
            "select digest from research_reports where run=?", (run,)
        ).fetchall()
        results = dag.execute("select outcome from research_runs where run=?", (run,)).fetchall()
        points = dag.execute(
            "select seq,digest from research_rows where series=? order by seq", (series,)
        ).fetchall()
    if points:
        assert points == [(quote[0], digest(quote)) for quote in training()["quotes"]]
    saved = json.loads(results[0][0]) if results else None
    if p["complete"]:
        assert p == saved and confirmations
    return dict(
        state=p["state"],
        receipt_count=len(receipts),
        confirmation_count=len(confirmations),
        results=len(results),
        points=len(points),
        run=run,
        reference=saved["reference"] if saved else None,
    )


def exercise(client, control, project):
    result = {}
    for owner in ("dag", "gateway"):
        for fault in TRIAL[owner]:
            series = "partial-" + fault
            sample = {**training(), "series": series}
            with partial_write(project / owner / "state.sqlite", TRIGGERS[fault]):
                reply = client.call("submit", request_id=series, dag=sample)
                assert not reply["progress"]["complete"], f"{fault}: unconfirmed study result"
            rows = [observed(project, series, reply)]
            for op in ("resume", "lookup"):
                again = client.call(op, request_id=series)
                assert again["receipt"] == reply["receipt"]
                rows.append(observed(project, series, again))
            result[fault] = rows
    for service in ("dag", "gateway"):
        control("crash", service=service)
        control("start", service=service)
    for fault, rows in result.items():
        series = "partial-" + fault
        rows.append(observed(project, series, client.call("lookup", request_id=series)))
    verify(result)
    return result


def verify(result):
    want = EXPECTED["study"]
    assert set(result) == set(TRIAL["dag"] + TRIAL["gateway"])
    runs = set()
    for owner in ("dag", "gateway"):
        for fault in TRIAL[owner]:
            actual = columns(result[fault])
            for field in ("receipt_count", "confirmation_count"):
                assert actual[field] == want[field]
            assert actual["state"] == want["states"]
            assert actual["results"] == want[owner]["results"]
            assert actual["points"] == want[owner]["points"]
            (run,) = set(actual["run"])
            assert run not in runs
            runs.add(run)
            ref = actual["reference"][-1]
            assert ref["run"] == run and len(ref["digest"]) == 64
            assert actual["reference"] == [ref if n else None for n in want[owner]["results"]]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("checks require assertions")
    from qmtl_runtime.artifact import artifact
    from .latency_io import kernel_path

    path = kernel_path()
    result = dict(
        artifact=artifact(path),
        trials={key: recording(path, key) for key in DATA["recording"]["faults"]},
    )
    verify_recording(result, artifact(path))
    print(json.dumps(result))
