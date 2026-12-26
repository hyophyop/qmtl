"""Damage only a fresh study created in the disposable conformance project."""

from __future__ import annotations

from contextlib import closing, contextmanager
from pathlib import Path
import json
import sqlite3

from .forecast_cases import DATA, WANT, decision, digest, training

DAMAGE = DATA["damage"]
EXPECTED = WANT["integrity"]


def connect(path: Path):
    return closing(sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=rw", uri=True))


def image(db, series):
    checks = db.execute(
        "select * from research_rows where series=? and version=1 order by seq", (series,)
    ).fetchall()
    results = [
        (identifier, seal)
        for identifier, raw, seal in db.execute("select run,dag,seal from research_runs order by run")
        if (body := json.loads(raw)).get("series") == series and body["version"] == 1
    ]
    return checks, results


@contextmanager
def damaged(path, control, fault, series, run):
    """Save the exact records. Never fabricate the restored digest or result."""
    control("crash", service="dag")
    with connect(path) as db, db:
        checks, results = image(db, series)
        assert [item[4] for item in checks] == DAMAGE["committed"] + [11]
        assert len(results) == 3 and run in {row[0] for row in results}
        if fault == "missing_result":
            table = "research_runs"
            row = db.execute("select * from research_runs where run=?", (run,)).fetchone()
            assert row and row[0] == run
            assert db.execute("delete from research_runs where run=?", (run,)).rowcount == 1
        else:
            table = "research_rows"
            (row,) = (item for item in checks if item[4] == DAMAGE["affected"])
            assert row[-1] == digest(DATA["fit"]["quotes"][DAMAGE["affected"] - 1])
            where = " where subject=? and market=? and series=? and version=? and seq=?"
            if fault == "missing_check":
                assert db.execute("delete from research_rows" + where, row[:-1]).rowcount == 1
            else:
                assert fault == "altered_check"
                change = digest(DATA["correction"]["quote"])
                assert (
                    db.execute(
                        "update research_rows set digest=?" + where, (change, *row[:-1])
                    ).rowcount
                    == 1
                )
        broken = image(db, series)
    control("start", service="dag")
    result = {}
    try:
        yield result
    finally:
        control("crash", service="dag")
        with connect(path) as db, db:
            # Inspect before repair. The exercise fails on a new outcome
            # or even one extra quote from an otherwise valid extension.
            actual = image(db, series)
            unchanged = actual == broken
            result.update(new_rows=len(actual[0]) - len(broken[0]), unchanged=unchanged)
            if table == "research_runs":
                db.execute("insert into research_runs values(?,?,?,?,?,?)", row)
            elif fault == "missing_check":
                if unchanged:
                    db.execute("insert into research_rows values(?,?,?,?,?,?)", row)
            else:
                db.execute("update research_rows set digest=?" + where, (row[-1], *row[:-1]))
        control("start", service="dag")
    assert unchanged, "the held request changed durable evidence"


def exercise(client, control, project: Path, fault: str):
    series = "repair-" + fault

    def submit(key, sample):
        return client.call("submit", request_id=series + "-" + key, dag={**sample, "series": series})

    def held(reply):
        progress = reply["progress"]
        assert progress["state"] == EXPECTED["unverified"] and progress["complete"] is False
        assert progress["stage"] and progress["next"]
        assert "reference" not in progress and "result" not in progress
        assert progress["orders"] == EXPECTED["orders"] and progress["trading"] is False
        return reply["receipt"]

    original = submit("fit", training())
    model = original["progress"]["reference"]
    pred = submit("score", decision(model))
    old = pred["progress"]
    assert old["result"]["score"]["rate"] == EXPECTED["restored"]
    unaffected_input = training()
    unaffected_input["quotes"] = unaffected_input["quotes"][2:]
    subset = submit("subset", unaffected_input)
    unaffected_run = subset["receipt"]["run"]
    changed = {**training(revised=True), "version": 1}
    mixed = training()
    mixed["quotes"].extend(DAMAGE["extensions"])
    mixed["completed_ms"] = 660
    run = model["run"]
    with damaged(project / "dag/state.sqlite", control, fault, series, run) as result:
        for op in ("lookup", "trace", "resume"):
            assert held(client.call(op, run=run)) == original["receipt"]
            assert held(client.call(op, run=pred["receipt"]["run"])) == pred["receipt"]
        identical = held(submit("same", training()))
        conflict = held(submit("change", changed))
        more = held(submit("extend", mixed))
        # An earlier ordinary conflict cannot hide a damaged later row.
        twice = training()
        twice["quotes"][0][4:] = [99, 100]
        both = held(submit("both", twice))
        prior = client.call("lookup", run=unaffected_run)
        assert prior["progress"] == subset["progress"]
        unaffected = prior["progress"]["state"]
        assert unaffected == EXPECTED["unaffected"]
        next_model = submit("correct", training(revised=True))["progress"]["reference"]
        other = submit("revised", decision(next_model, version=2))["progress"]
        assert other["result"]["score"]["rate"] == EXPECTED["revised"]
    prior = client.call("lookup", run=run)
    assert prior["receipt"] == original["receipt"] and prior["progress"] == original["progress"]
    assert client.call("resume", run=pred["receipt"]["run"])["progress"] == old

    def resume(receipt):
        reply = client.call("resume", run=receipt["run"])
        assert reply["receipt"] == receipt
        return reply["progress"]

    restored = resume(identical)
    assert restored["result"] == original["progress"]["result"]
    healthy = resume(conflict)
    assert healthy["state"] == EXPECTED["changed_when_healthy"]
    assert resume(both)["state"] == EXPECTED["changed_when_healthy"]
    assert resume(more)["complete"] is True
    return dict(
        fault=fault,
        withheld=len({receipt["run"] for receipt in (identical, conflict, more, both)}),
        **result,
        unaffected=unaffected,
        original=old["result"]["score"]["rate"],
        revised=other["result"]["score"]["rate"],
        restored=restored["result"]["buckets"],
        conflict=healthy["state"],
        orders=healthy["orders"],
    )


def verify(observed):
    assert observed == [
        dict(
            fault=fault,
            withheld=4,
            new_rows=EXPECTED["new_rows"],
            unchanged=True,
            unaffected=EXPECTED["unaffected"],
            original=EXPECTED["restored"],
            revised=EXPECTED["revised"],
            restored=WANT["buckets"],
            conflict=EXPECTED["changed_when_healthy"],
            orders=EXPECTED["orders"],
        )
        for fault in DAMAGE["faults"]
    ]
