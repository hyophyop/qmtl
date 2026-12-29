"""Cross-check command projections using real paper receipts on the installed readers."""

import json
from pathlib import Path

from installed_run_progress import check_batches
from qmtl import Recording, evaluate, read_strategy, simulate
from qmtl_runtime.authoring import summary
from qmtl_runtime.transport import encode
from run_command_cases import invalid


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


def check_commands(folder, rust, channel, world):
    spec = json.loads(Path(__file__).with_name("run_commands.json").read_bytes())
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

            errors = []
            for label, wrong in invalid(spec, name, action, actual["progress"]):
                report = dict(
                    actual["summary"],
                    commands=len(wrong["orders"]),
                    hypothetical=len(wrong["hypothetical"]),
                )
                errors.append({**actual, "progress": wrong, "summary": report})
                labels.append(label)
            good = list(prefixes(spec, name, action, actual))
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
        assert sorted(labels) == sorted(spec["expected"]["first_difference"])
    check_batches(
        folder,
        rust,
        batches,
        script,
        expected,
        stage="run_commands",
        prefixes=valid,
        contradictions=refused,
    )
