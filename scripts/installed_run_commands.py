"""Cross-check command projections using real paper receipts on the installed readers."""

import json
from pathlib import Path

from installed_run_progress import check_batches
from qmtl import Recording, evaluate, read_strategy, simulate
from qmtl_runtime.authoring import summary
from qmtl_runtime.transport import encode
from run_command_cases import invalid
from run_row_cases import row_cases
from summary_observation_cases import cases as summary_cases


def prefixes(spec, name, action, actual):
    receipt, status = actual["receipt"], actual["progress"]
    entries = spec["expected"]["rows"][name]
    key = spec["input"]["projections"][action]
    assert [
        [i, row["command"]] for i, row in enumerate(status["rows"], 1) if row["command"]
    ] == entries
    assert status[key] == [cmd for _, cmd in entries]
    for stop, count in zip(
        spec["input"]["prefixes"][name], spec["expected"]["prefix_counts"][name], strict=True
    ):
        part = dict(
            status,
            rows=status["rows"][:stop],
            state="propagated",
            stage="propagated",
            complete=False,
        )
        part[key] = status[key][:count]
        yield {**actual, "progress": part, "summary": summary(receipt, part)}
    assert len(status["rows"]) == stop


def command_cases(spec, name, action, actual):
    errors, labels = [], []
    for label, wrong in invalid(spec, name, action, actual["progress"]):
        report = dict(
            actual["summary"],
            commands=len(wrong["orders"]),
            hypothetical=len(wrong["hypothetical"]),
        )
        errors.append({**actual, "progress": wrong, "summary": report})
        labels.append(label)
    return list(prefixes(spec, name, action, actual)), errors, labels


def check_commands(folder, rust, channel, world):
    for stage, cases in (
        ("run_commands", command_cases),
        ("run_rows", row_cases),
        ("summary_observations", summary_cases),
    ):
        spec = json.loads(Path(__file__).with_name(f"{stage}.json").read_bytes())
        check_recordings(folder, rust, channel, world, stage, spec, cases)


def check_recordings(folder, rust, channel, world, stage, spec, cases):
    health = dict(op="health")
    script = [(health, dict(ok=True, value=channel.call(health)), 0)]
    batches, expected = [], []
    valid = refused = 0
    for action, mode in (("evaluate", evaluate), ("simulate", simulate)):
        labels = []
        for name, (raw, tape) in spec["recordings"].items():
            handle = world.submit(
                read_strategy(encode(raw)), data=Recording(tape), action=mode
            ).wait()
            lookup = dict(op="lookup", run=handle.run)
            actual = channel.call(lookup)
            assert actual["receipt"]["action"] == action

            def add(payload):
                script.append((lookup, dict(ok=True, value=payload), 0))

            def observe(payload):
                add(payload)
                status = payload["progress"]
                expected.append([handle.run, status["state"], status["stage"], status["complete"]])

            good, errors, tested = cases(spec, name, action, actual)
            labels.extend(tested)
            batches.append([str(handle.reference()), len(good) + len(errors)])
            refusal = spec["expected"]["invalid"]
            add(errors[0])
            expected.append(refusal)
            add(actual)
            for part in good:
                observe(part)
            for wrong in errors:
                add(wrong)
                expected.append(refusal)
            add(errors[-1])
            expected.append(refusal)
            observe(actual)
            valid += len(good)
            refused += len(errors)
        plan = spec["input"]
        planned = [*plan["edits"], *plan.get("other", []), *plan.get("prefix_edits", [])]
        assert sorted(labels) == sorted(planned)
    check_batches(
        folder,
        rust,
        batches,
        script,
        expected,
        stage=stage,
        prefixes=valid,
        contradictions=refused,
    )
