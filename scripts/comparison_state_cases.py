"""Build comparison inputs and edit exactly one observation at a time."""

from copy import deepcopy
import json
from pathlib import Path


def bundle():
    from . import amount_state_cases as amounts, bar_age_cases as bars, state_edit_cases as edits

    path = Path(__file__).resolve().parents[1] / "contracts/fixtures/comparison_state.json"
    spec = json.loads(path.read_bytes())
    window, quotes, _ = bars.age_sample(512)
    data = spec["input"]
    delayed = edits.declaration("replace_only")
    delayed["decision"]["updates"][0][:2] = data["late_initial"]
    empty = edits.declaration("original")
    empty["decision"]["updates"] = data["stateless"]["updates"]
    empty["decision"]["output"][1] = data["stateless"]["guard"]
    prefixed = edits.tape()
    prefixed["events"].insert(0, data["advance"])
    spec["tapes"] = {
        "edits": edits.tape(), "prefixed": prefixed, "amount": amounts.tape(), "window": quotes,
    }
    spec["plans"] = {
        **{key: edits.declaration(key) for key in ("original", "edited")},
        "replace_only": delayed,
        "stateless": empty,
        "amount": amounts.declaration(),
        "edit": amounts.declaration("edit"),
        "window": window,
    }
    return spec


def sides(spec, name):
    left, right, tape = spec["input"]["cases"][name]
    return spec["plans"][left], spec["plans"][right], spec["tapes"][tape]


def verify(spec, name, report):
    assert report["status"] == "complete"
    item = report["first"]["private"]
    observed = [item[key] if item else None for key in ("row", "left", "right")]
    assert [report["aligned"], *observed] == spec["expected"]["first"][name]


def replace(item, path, new):
    *parents, last = path.split(".")
    for field in parents:
        item = item[field]
    if last in item:
        assert type(item[last]) is not type(new) or item[last] != new
    item[last] = new


def edits(spec, name, report):
    for key, (case, path, value) in spec["input"]["reports"].items():
        if case != name:
            continue
        changed = deepcopy(report)
        if path:
            replace(changed["first"]["private"], path, value)
        else:
            changed["first"]["private"] = value
        yield key, changed


def history(spec, name, side, progress):
    for key, (case, which, number, path, value) in spec["input"]["histories"].items():
        if case == name and which == side:
            changed = deepcopy(progress)
            replace(changed["rows"][number - 1]["private"], path, value)
            yield key, changed


def reverse(report):
    def flip(item):
        return None if item is None else dict(item, left=item["right"], right=item["left"])

    return dict(
        flip(report),
        first={key: flip(item) for key, item in report["first"].items()},
        timeline=flip(report["timeline"]),
    )
