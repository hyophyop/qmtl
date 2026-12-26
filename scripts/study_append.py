"""Hold a later research result if saving it would damage an earlier fact."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from .confirmation_checks import columns, partial_write
from .dispatch_cases import case
from .forecast_cases import decision, grading, primary_results, training
from .forecast_repair import connect

DATA, WANT = case("study_append")
RESULTS = primary_results()
TRIALS = {
    f"{stage}/{fault}": (stage, owner, fault)
    for stage in DATA["stages"]
    for owner, faults in DATA["faults"].items()
    for fault in faults
}


def fault_statement(fault: str, parent: str) -> str:
    """Inject one change into the same owner transaction, in a disposable project."""
    action, target_kind = fault.split("_", 1)
    table, column = {
        "prior_point": ("research_rows", "digest"),
        "parent": ("research_runs", "seal"),
        "prior_confirmation": ("research_reports", "digest"),
    }[target_kind]
    if target_kind == "prior_point":
        target = (
            "subject=new.subject and market=new.market and series=new.series "
            f"and version=new.version and seq={DATA['point']}"
        )
    else:
        if not (parent.isascii() and parent.isalnum()):
            raise ValueError("invalid parent ID")
        target = f"run='{parent}'"
    effect = {
        "lose": f"delete from {table}",
        "change": f"update {table} set {column}='lost'",
    }[action]
    return f"after insert on {table} begin {effect} where {target}; end"


@dataclass(frozen=True)
class Evidence:
    receipts: dict
    confirmations: dict
    results: dict
    points: dict

    def preserves(self, prior: Evidence) -> bool:
        return all(
            before.items() <= after.items()
            for before, after in (
                (prior.receipts, self.receipts),
                (prior.confirmations, self.confirmations),
                (prior.results, self.results),
                (prior.points, self.points),
            )
        )


def evidence(project: Path, series: str) -> Evidence:
    with (
        connect(project / "gateway/state.sqlite") as gateway,
        connect(project / "dag/state.sqlite") as dag,
    ):
        receipts = dict(
            gateway.execute(
                "select request_id,run from receipts where request_id glob ?", (series + "-*",)
            )
        )
        confirmations = dict(
            gateway.execute(
                """select run,digest from research_reports join receipts using(run)
                   where request_id glob ?""",
                (series + "-*",),
            )
        )
        outcomes = {}
        for run in receipts.values():
            record = dag.execute(
                "select seal,outcome from research_runs where run=?", (run,)
            ).fetchone()
            if record is not None:
                outcomes[run] = record
        points = dict(
            dag.execute(
                "select seq,digest from research_rows where series=? and version=1", (series,)
            )
        )
    return Evidence(receipts, confirmations, outcomes, points)


def observe(reply, current: Evidence, prior: Evidence):
    r, p = reply["receipt"], reply["progress"]
    run = r["run"]
    assert r["accepted"] and current.receipts[r["request_id"]] == run
    assert p["trading"] is False and len(p["orders"]) == WANT["orders"]
    result = current.results.get(run)
    saved = json.loads(result[1]) if result else None
    if saved:
        assert saved["result"] == RESULTS[r["action"]] and saved["reference"]["run"] == run
    if p["complete"]:
        assert p == saved and run in current.confirmations
    else:
        assert p["stage"] == WANT["held_stage"] and p["next"]
        assert "reference" not in p and "result" not in p
    return dict(
        state=p["state"],
        held_stage=None if p["complete"] else p["stage"],
        orders=len(p["orders"]),
        previous_unchanged=current.preserves(prior),
        receipts=len(current.receipts),
        confirmations=len(current.confirmations),
        results=len(current.results),
        points=len(current.points),
        run=run,
        reference=saved["reference"] if saved else None,
    )


def check_parents(client, parents):
    for parent in parents:
        reply = client.call("lookup", run=parent["receipt"]["run"])
        assert reply["receipt"] == parent["receipt"] and reply["progress"] == parent["progress"]


def trial(client, project, stage, owner, fault):
    series = f"append-{stage}-{fault}"

    def submit(dag):
        return client.call(
            "submit", request_id=series + "-" + dag["kind"], dag={**dag, "series": series}
        )

    parents = [submit(training())]
    proposed = decision(parents[0]["progress"]["reference"])
    if stage == "grade":
        parents.append(submit(proposed))
        proposed = grading(parents[1]["progress"]["reference"])
    for parent in parents:
        assert parent["progress"]["result"] == RESULTS[parent["receipt"]["action"]]
    before = evidence(project, series)
    program = fault_statement(fault, parents[-1]["receipt"]["run"])
    with partial_write(project / owner / "state.sqlite", program):
        first = submit(proposed)
        assert not first["progress"]["complete"], (stage, fault)
    receipt = first["receipt"]
    rows = [observe(first, evidence(project, series), before)]
    check_parents(client, parents)
    other = client.call(
        "submit", request_id="other-" + series, dag={**training(True), "series": series}
    )
    for action in ("resume", "repeat", "lookup"):
        reply = (
            submit(proposed)
            if action == "repeat"
            else client.call(action, request_id=receipt["request_id"])
        )
        assert reply["receipt"] == receipt
        rows.append(observe(reply, evidence(project, series), before))
    observed = dict(rows=rows, other_revision=other["progress"]["state"])
    return observed, (series, parents, receipt, before)


def exercise(client, control, project: Path):
    results, reopen = {}, {}
    for key, (stage, owner, fault) in TRIALS.items():
        results[key], reopen[key] = trial(client, project, stage, owner, fault)
    for service in ("dag", "gateway"):
        control("crash", service=service)
        control("start", service=service)
    for key, (series, parents, receipt, before) in reopen.items():
        check_parents(client, parents)
        reply = client.call("lookup", run=receipt["run"])
        assert reply["receipt"] == receipt
        results[key]["rows"].append(observe(reply, evidence(project, series), before))
    verify(results)
    return results


def verify(results):
    assert results.keys() == TRIALS.keys()
    runs = set()
    steps = len(DATA["steps"])
    for key, (stage, owner, _) in TRIALS.items():
        want = WANT[stage]
        trial = results[key]
        assert trial["other_revision"] == WANT["other_revision"]
        actual = columns(trial["rows"])
        assert actual["state"] == WANT["states"]
        assert actual["held_stage"] == [WANT["held_stage"]] + [None] * (steps - 1)
        assert actual["orders"] == [WANT["orders"]] * steps
        assert actual["previous_unchanged"] == [WANT["previous_unchanged"]] * steps
        assert actual["receipts"] == want["receipts"]
        assert actual["confirmations"] == want["confirmations"]
        for field, values in want[owner].items():
            assert actual[field] == values
        ref = actual["reference"][-1]
        assert len(ref["digest"]) == 64 and ref["run"] not in runs
        runs.add(ref["run"])
        assert actual["run"] == [ref["run"]] * steps
        # A lost confirmation leaves the DAG owner's exact result in place.
        first = ref if owner == "gateway" else None
        assert actual["reference"] == [first] + [ref] * (steps - 1)
