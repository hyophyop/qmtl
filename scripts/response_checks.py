"""Cut real SDK replies after a valid JSON prefix on a disposable deployment."""

from __future__ import annotations

from .dispatch_cases import case
from .forecast_repair import connect
from .receipt_checks import DAGS, SAMPLE, applied, counts, settled

DATA, WANT = case("response_completion")
REQUEST = "short-reply"


def cut(client, op: str) -> dict:
    key = {} if op == "ready" else {"request_id": REQUEST}
    fault = dict(operation=op, missing=DATA["missing"])
    client.operate("lose_response", fault=fault, **key)
    kind = "writes" if op in DATA["writes"] else "reads"
    params = dict(dag=DAGS["analyze"]) if op == "submit" else {}
    failure = client.call(op, **key, **params, expect=WANT[kind]["error"])
    attempts = client.operate("lose_response", fault="finish")["matches"]
    assert failure["next"] and not {"receipt", "value", "progress"} & failure.keys()
    return dict(stage=failure["stage"], error=failure["error"], attempts=attempts)


def commands(project) -> int:
    with connect(project / "dag/state.sqlite") as db:
        return db.execute("select count(*) from paper_commands").fetchone()[0]


def exercise(client, project):
    before = counts(project)
    recorded = commands(project)
    observed = {"submit": cut(client, "submit")}
    after = counts(project)
    assert after == {key: count + 1 for key, count in before.items()}
    with connect(project / "gateway/state.sqlite") as db:
        [(run,)] = db.execute("select run from receipts where request_id=?", (REQUEST,)).fetchall()

    receipt = client.call("lookup", request_id=REQUEST)["receipt"]
    assert receipt["run"] == run
    results = settled(client.call, run)
    effects = applied(project)
    for op in [*DATA["reads"], "resume"]:
        observed[op] = cut(client, op)
    recovered = client.call("trace", request_id=REQUEST)
    final, observed_effects = counts(project), applied(project)
    assert after == final and effects == observed_effects
    assert recovered["progress"]["results"] == results
    assert recovered["grant"]["trade"] is False
    report = dict(
        responses=observed,
        run=run,
        recovered=recovered["receipt"]["run"],
        same_run=recovered["receipt"] == receipt,
        applied=[n for owner, n, _ in effects if owner == run],
        extra=dict(
            retries=sum(reply["attempts"] - 1 for reply in observed.values()),
            receipts=final["receipts"] - after["receipts"],
            applications=len(observed_effects) - len(effects),
            commands=commands(project) - recorded,
        ),
    )
    verify(report)
    return report


def verify(report):
    expected = {
        op: {**WANT[kind], "attempts": 1} for kind in ("reads", "writes") for op in DATA[kind]
    }
    assert report["responses"] == expected
    assert all(type(reply["attempts"]) is int for reply in report["responses"].values())
    assert isinstance(report["run"], str) and report["run"] == report["recovered"] != ""
    assert report["same_run"] is WANT["same_run"]
    assert report["applied"] == SAMPLE["applied"]
    assert all(type(n) is int for n in (*report["applied"], *report["extra"].values()))
    assert report["extra"] == WANT["extra"]
