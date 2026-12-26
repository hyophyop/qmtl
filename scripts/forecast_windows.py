"""A revision keeps one time grid when submissions arrive in disjoint windows."""

from __future__ import annotations

from .forecast_cases import DATA, WANT, decision, grading, training
from .forecast_repair import connect

CASES = DATA["windows"]
CHECKS = WANT["window_checks"]


def window(series, name):
    return {
        **training(),
        "series": series,
        "quotes": CASES[name],
        "completed_ms": CASES["completed_ms"],
    }


def exercise(client, control, project):
    def submit(key, dag):
        result = client.call("submit", request_id="win-" + key, dag=dag)
        assert result["grant"]["trade"] is False and result["receipt"]["accepted"]
        progress = result["progress"]
        assert not progress["orders"] and progress["trading"] is False
        return result

    def original(step):
        return {**step, "series": "split"}

    first = submit("fit", original(training()))
    reference = first["progress"]["reference"]
    cases = []
    for group in ("admitted", "conflicts"):
        for number, names in enumerate(CHECKS[group]):
            key = f"{group}-{number}"
            prior = [submit(key + "-" + name, window(key, name)) for name in names[:-1]]
            assert all(r["progress"]["complete"] for r in prior)
            cases.append((key, names, group, prior))
    control("crash", service="dag")
    control("start", service="dag")

    def count(key):
        with connect(project / "dag/state.sqlite") as db:
            return db.execute("select count(*) from research_rows where series=?", (key,)).fetchone()[0]

    def reject(key, name):
        before = count(key)
        outcome = submit(key + "-" + name, window(key, name))
        progress = outcome["progress"]
        assert progress["state"] == CHECKS["state"] and progress["stage"] == CHECKS["stage"]
        assert not progress["complete"] and progress["next"]
        assert "reference" not in progress and "result" not in progress
        assert count(key) - before == CHECKS["new_rows"]
        return outcome

    shifted = reject("split", "shifted")
    forecast = submit("decision", original(decision(reference)))["progress"]
    graded = submit("grade", original(grading(forecast["reference"])))["progress"]
    # Retrying the refusal after admitting the healthy rows keeps its first cause.
    retried = client.call("resume", run=shifted["receipt"]["run"])
    assert retried["receipt"] == shifted["receipt"] and retried["progress"] == shifted["progress"]
    items = []
    for key, names, group, prior in cases:
        if group == "admitted":
            result = submit(key + "-" + names[-1], window(key, names[-1]))
            assert result["progress"]["complete"]
        else:
            result = reject(key, names[-1])
        for earlier in prior:
            again = client.call("lookup", run=earlier["receipt"]["run"])
            assert again["progress"] == earlier["progress"]
        items.append([names, result["progress"]["state"], count(key)])
    return dict(
        checks=items,
        refused=shifted["progress"]["stage"],
        restored=forecast["result"]["score"]["rate"],
        grade=graded["result"]["brier"],
        orders=graded["orders"],
    )


def verify(summary):
    expected = [
        [names, "complete", sum(len(CASES[k]) for k in names)] for names in CHECKS["admitted"]
    ] + [
        [names, CHECKS["state"], sum(len(CASES[k]) for k in names[:-1])]
        for names in CHECKS["conflicts"]
    ]
    assert summary == dict(
        checks=expected,
        refused=CHECKS["stage"],
        restored=WANT["score"]["rate"],
        grade=WANT["grade"]["brier"],
        orders=[],
    )
