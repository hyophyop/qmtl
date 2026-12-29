"""Create one altered copy per observed problem, independent of the SDK validators."""

from copy import deepcopy
import json
from pathlib import Path


def bundle():
    from .bar_age_cases import age_sample
    from .run_command_cases import bundle as command_cases

    root = Path(__file__).resolve().parents[1] / "contracts/fixtures"
    spec = json.loads((root / "run_rows.json").read_bytes())
    program, tape, _ = age_sample(spec["input"]["window"]["closed_bars"])
    spec["recordings"] = {**command_cases()["recordings"], "window": [program, tape]}
    return spec


def verify_rows(spec, name, rows):
    want = spec["expected"]
    assert len(rows) == want["counts"][name]
    index, *expected = want["bid"][name]
    row = rows[index - 1]
    event, command = row["event"], row["command"]
    assert row["intent"] == "bid"
    assert [
        event["market"], event["seq"], row["market"], row["bid"], row["lots"],
        command[0] if command else None,
    ] == expected
    versions = want["versions"][name]
    if versions is None:
        assert all("private" not in row for row in rows)
    elif isinstance(versions, dict):
        for index, version in versions.items():
            assert rows[int(index) - 1]["private"]["version"] == version
    else:
        assert [r["private"]["version"] for r in rows] == versions


def altered(spec, name, rows):
    for label, (source, number, path, replacement) in spec["input"]["edits"].items():
        if source != name:
            continue
        changed = list(rows)
        row = changed[number - 1] = deepcopy(rows[number - 1])
        *fields, key = path.split(".")
        for field in fields:
            row = row[field]
        row[key] = replacement
        yield label, number, changed


def row_cases(spec, name, action, actual):
    from qmtl_runtime.authoring import summary

    status = actual["progress"]
    rows = status["rows"]
    assert actual["receipt"]["action"] == action
    verify_rows(spec, name, rows)
    journal = "orders" if action == "simulate" else "hypothetical"

    def prefix(stop):
        part = dict(
            status,
            rows=rows[:stop],
            state="propagated",
            stage="propagated",
            complete=False,
        )
        part[journal] = [row["command"] for row in part["rows"] if row["command"]]
        return dict(actual, progress=part, summary=summary(actual["receipt"], part))

    # A prefix can end right at the affected row. The older summary exposes no first result.
    first_bad = spec["expected"]["bad_rows"][name][0]
    partial = prefix(first_bad)
    first = {"first_decision", "valid_decisions", "first_input_hold", "first_command_hold"}
    legacy = dict(actual, summary={k: v for k, v in actual["summary"].items() if k not in first})
    good = [prefix(0), partial, legacy]
    errors = []
    labels = []
    for label, number, changed in altered(spec, name, rows):
        labels.append(label)
        errors.append(dict(actual, progress=dict(status, rows=changed)))
        if number == first_bad:
            errors.append(dict(partial, progress=dict(partial["progress"], rows=changed[:number])))
            errors.append(dict(legacy, progress=dict(status, rows=changed)))
    return good, errors, labels
