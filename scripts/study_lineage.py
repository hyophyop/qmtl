"""Check lost parent evidence with both old and new descendant receipts."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path

from .dispatch_cases import case
from .forecast_cases import decision, digest, grading, primary_results, training
from .forecast_repair import connect
from .study_append import Evidence, check_parents, evidence

DATA, WANT = case("study_lineage")
RESULTS = primary_results()
TRIALS = {
    f"{ancestor}/{child}/{fault}": (ancestor, child, service, fault)
    for ancestor, child in DATA["dependencies"]
    for service, faults in DATA["faults"].items()
    for fault in faults
}
TABLES = {
    "result": ("research_runs", "seal"),
    "confirmation": ("research_reports", "digest"),
    "binding": ("receipt_bindings", "seal"),
    "definition": ("receipts", "dag"),
}


@dataclass(frozen=True)
class Sample:
    series: str
    inputs: dict
    replies: dict
    before: Evidence

    @classmethod
    def create(cls, client, project: Path, series: str):
        inputs, replies = {}, {}
        ref = None
        for kind, make in (("fit", training), ("forecast", decision), ("grade", grading)):
            body = make(ref) if ref else make()
            inputs[kind] = dict(body, series=series)
            reply = client.call("submit", request_id=series + "-" + kind, dag=inputs[kind])
            assert reply["progress"]["result"] == RESULTS[kind]
            ref = reply["progress"]["reference"]
            replies[kind] = reply
        return cls(series, inputs, replies, evidence(project, series))

    def run(self, kind):
        return self.replies[kind]["receipt"]["run"]

    def call(self, client, step, kind, *, fresh):
        request = self.series + ("-new" if fresh else "-" + kind)
        if step in ("submit", "repeat"):
            return client.call("submit", request_id=request, dag=self.inputs[kind])
        return client.call("lookup" if step == "reopen" else step, request_id=request)


def replacement(row):
    """A different result whose local checks agree, unlike the other owner's copy."""
    binding, dag, report = map(json.loads, row[2:5])
    change = DATA["replacement"]
    result = report["result"]
    result[change[dag["kind"]]] += change["delta_ms"]
    report["reference"]["digest"] = digest(dict(binding=binding, result=result))
    encoded = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
    return encoded, digest([binding, dag, report])


def alter(db, fault: str, run: str):
    action, target = fault.split("_", 1)
    table, column = TABLES[target]
    row = db.execute(f"select * from {table} where run=?", (run,)).fetchone()
    assert row
    if action == "lose":
        changed = db.execute(f"delete from {table} where run=?", (run,))
    elif action == "replace":
        assert target == "result"
        changed = db.execute(
            "update research_runs set outcome=?,seal=? where run=?", (*replacement(row), run)
        )
    else:
        assert action == "change"
        value = b"{}" if column == "dag" else "0" * 64
        changed = db.execute(f"update {table} set {column}=? where run=?", (value, run))
    assert changed.rowcount == 1
    return table, run, row


@contextmanager
def damaged(project, control, samples) -> Iterator[None]:
    # Each case has its own source. Restart the owner once for the whole batch.
    originals = {}
    for service in DATA["faults"]:
        control("crash", service=service)
        with connect(project / service / "state.sqlite") as db, db:
            originals[service] = [
                alter(db, fault, samples[key].run(ancestor))
                for key, (ancestor, _, role, fault) in TRIALS.items()
                if service == role
            ]
        control("start", service=service)
    try:
        yield
    finally:
        for service, records in originals.items():
            control("crash", service=service)
            with connect(project / service / "state.sqlite") as db, db:
                for table, run, row in records:
                    db.execute(f"delete from {table} where run=?", (run,))
                    placeholders = ",".join("?" for _ in row)
                    db.execute(f"insert into {table} values({placeholders})", row)
            control("start", service=service)


def writes(current: Evidence, before: Evidence) -> dict:
    assert current.preserves(before)
    return dict(
        receipts=len(current.receipts) - len(before.receipts),
        reports=len(current.confirmations) - len(before.confirmations),
        results=len(current.results) - len(before.results),
        points=len(current.points) - len(before.points),
    )


def held(reply, key: str):
    progress = reply["progress"]
    assert progress["state"] == WANT["held"], (key, progress["state"])
    assert progress["stage"] == WANT["stage"] and progress["next"]
    assert not progress["complete"] and "reference" not in progress and "result" not in progress
    assert progress["orders"] == [] and progress["trading"] is False
    return progress["state"]


def submit_while_damaged(client, project, sample, kind, key):
    before = evidence(project, sample.series)
    existing, fresh = [], []
    for action in DATA["existing"]:
        reply = sample.call(client, action, kind, fresh=False)
        assert reply["receipt"] == sample.replies[kind]["receipt"]
        existing.append(held(reply, key + "/" + action))
    receipt = None
    for action in DATA["fresh"]:
        reply = sample.call(client, action, kind, fresh=True)
        receipt = receipt or reply["receipt"]
        assert receipt == reply["receipt"]
        fresh.append(held(reply, key + "/" + action))
    saved = writes(evidence(project, sample.series), before)
    assert saved == WANT["held_writes"], key
    other = client.call(
        "submit", request_id="other-" + sample.series, dag=dict(training(True), series=sample.series)
    )
    return receipt, dict(
        existing=existing,
        fresh=fresh,
        original=sample.run(kind),
        resumed=receipt["run"],
        held_writes=saved,
        other_revision=other["progress"]["state"],
        restored=[],
    )


def exercise(client, control, project: Path):
    samples = {
        key: Sample.create(client, project, f"lineage-{i}") for i, key in enumerate(TRIALS)
    }
    receipts, results, recovered = {}, {}, {}
    with damaged(project, control, samples):
        for key, (_, kind, _, _) in TRIALS.items():
            receipts[key], results[key] = submit_while_damaged(
                client, project, samples[key], kind, key
            )
    for action in DATA["restored"]:
        if action == "reopen":
            for service in DATA["faults"]:
                control("crash", service=service)
                control("start", service=service)
        for key, (_, kind, _, _) in TRIALS.items():
            sample = samples[key]
            reply = sample.call(client, action, kind, fresh=True)
            assert reply["receipt"] == receipts[key]
            progress = reply["progress"].copy()
            if action == "trace":
                assert progress.pop("trace")["input"] == sample.inputs[kind]
            assert progress["result"] == RESULTS[kind] and progress["complete"]
            assert progress["orders"] == [] and progress["trading"] is False
            assert recovered.setdefault(key, progress) == progress
            current = writes(evidence(project, sample.series), sample.before)
            results[key]["restored"].append(dict(
                state=progress["state"], reference=progress["reference"], writes=current,
                orders=len(progress["orders"]),
            ))
    for sample in samples.values():
        check_parents(client, sample.replies.values())
    verify(results)
    return results


def verify(results):
    assert results.keys() == TRIALS.keys()
    runs = set()
    for trial in results.values():
        for group in ("existing", "fresh"):
            assert trial[group] == [WANT["held"]] * len(DATA[group])
        assert trial["held_writes"] == WANT["held_writes"]
        assert trial["other_revision"] == WANT["other_revision"]
        for run in (trial["original"], trial["resumed"]):
            assert run and run not in runs
            runs.add(run)
        ref = trial["restored"][0]["reference"]
        assert ref["run"] == trial["resumed"] and len(ref["digest"]) == 64
        assert trial["restored"] == [dict(
            state=WANT["restored"], reference=ref, writes=WANT["recovered_writes"],
            orders=WANT["orders"],
        )] * len(DATA["restored"])
