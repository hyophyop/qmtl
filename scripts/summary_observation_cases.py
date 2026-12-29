"""Change one summary claim at a time on genuine paper recordings."""

from copy import deepcopy
import json
from pathlib import Path

EXTENSION = {"first_decision", "valid_decisions", "first_input_hold", "first_command_hold"}


def bundle():
    from .first_result_cases import recordings
    from .run_row_cases import bundle as row_cases

    path = Path(__file__).resolve().parents[1] / "contracts/fixtures/summary_observations.json"
    spec = json.loads(path.read_bytes())
    sources = {
        "run_rows": row_cases()["recordings"],
        "first_result": {key: [raw, tape] for key, raw, tape in recordings()},
    }
    data = spec["input"]
    spec["recordings"] = {
        name: deepcopy(sources[source][key])
        for name, (source, key) in data["recordings"].items()
    }
    for name, stamp in data["last_stamp"].items():
        spec["recordings"][name][1]["events"][-1]["at"] = stamp
    return spec


def verify(payload, expected):
    report, status = payload["summary"], payload["progress"]
    attempted = next((i for i, r in enumerate(status["rows"], 1) if r["judged"]), None)
    first = report["first_decision"]
    assert [
        report["rows"], attempted, report["seq"], report["intent"], report["width_ticks"],
        report["interval_ms"], first and first["row"],
    ] == expected


def edit(actual, path, values):
    changed = deepcopy(actual)
    if path == "both.width":
        first = next(row for row in changed["progress"]["rows"] if row["judged"])
        first["width"] = changed["summary"]["width_ticks"] = values[0]
        return changed
    node = changed
    *fields, key = path.split(".")
    for field in fields:
        node = node[int(field) if isinstance(node, list) else field]
    old = node.pop(key)
    if values:
        (new,) = values
        assert json.dumps(old) != json.dumps(new)
        node[key] = new
    return changed


def legacy(payload):
    return dict(payload, summary={k: v for k, v in payload["summary"].items() if k not in EXTENSION})


def cases(spec, name, action, actual):
    from qmtl_runtime.authoring import summary

    want, plan = spec["expected"], spec["input"]
    assert actual["receipt"]["action"] == action
    for field in ("requested", "placement"):
        assert actual["summary"][field] == want[field]
    verify(actual, want["cases"][name])
    good, errors, tested = [legacy(actual)], [], []
    for label, (case, path, *values) in plan["edits"].items():
        if name == case:
            wrong = edit(actual, path, values)
            errors.extend([wrong, legacy(wrong)])
            tested.append(label)
    for label, (case, stop, key, new) in plan["prefix_edits"].items():
        if name != case:
            continue
        progress = actual["progress"]
        rows = progress["rows"][:stop]
        part = dict(progress, rows=rows, state="propagated", stage="propagated", complete=False)
        journal = "orders" if action == "simulate" else "hypothetical"
        part[journal] = [row["command"] for row in rows if row["command"] is not None]
        view = dict(actual, progress=part, summary=summary(actual["receipt"], part))
        verify(view, want["prefixes"][label])
        wrong = edit(view, "summary." + key, [new])
        good.extend([view, legacy(view)])
        errors.extend([wrong, legacy(wrong)])
        tested.append(label)
    return good, errors, tested
