"""Derive command placement and corrupt observations from two public recording cases."""

import json
import re
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"
CASE = json.loads((ROOT / "run_commands.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def expected_rows(name):
    result = json.loads((ROOT / DATA["sources"][name]).read_bytes())["expected"]
    if name == "amount":
        return result["commands"]
    # The independent ledger distinguishes marks, commands and fills.
    out = []
    for row, kind, key, *args in result["postings"]:
        if kind == "new":
            out.append([row, [key, kind, result["final_market"], *args]])
        if kind == "amend":
            out.append([row, [key, kind, *args]])
    assert [c for _, c in out] == result["orders"]
    return out


def test_nonempty_rows_determine_the_lists_on_all_prefixes():
    for name, limits in DATA["prefixes"].items():
        commands = expected_rows(name)
        assert commands == WANT["rows"][name]
        assert len({c[0] for _, c in commands}) == len(commands)
        assert [sum(i <= stop for i, _ in commands) for stop in limits] == WANT["prefix_counts"][
            name
        ]
    assert DATA["projections"] == {"evaluate": "hypothetical", "simulate": "orders"}


def well_formed(cmd):
    if type(cmd) is not list or not 3 <= len(cmd) <= 5:
        return False
    key, op, target, *values = cmd
    if not all(
        isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", s) for s in (key, target)
    ):
        return False
    if len(values) != {"new": 2, "amend": 1, "cancel": 0}.get(op):
        return False
    if not all(type(x) is int for x in values):
        return False
    return (not values or -(2**63) <= values[0] < 2**63) and (op != "new" or 0 < values[1] < 2**64)


def test_first_bad_row_including_equal_counts_and_equal_python_values():
    for label, (name, at, side, change) in DATA["edits"].items():
        original = expected_rows(name)
        rows = dict(deepcopy(original))
        journal = dict(deepcopy(original))
        if side in ("list", "both"):
            assert at in journal
            journal[at] = change
        if side in ("row", "both"):
            rows[at] = change
        seen = set()
        for i in sorted(rows.keys() | journal.keys()):
            record = journal.get(i)
            if not well_formed(record) or record[0] in seen:
                break
            if json.dumps(rows.get(i)) != json.dumps(record):
                break
            seen.add(record[0])
        else:
            raise AssertionError(label)
        assert i == WANT["first_difference"][label] == at
        assert len(journal) == len(original)


def test_removed_fields_and_reordered_lists_are_observable():
    original = expected_rows("amount")
    differences = WANT["first_difference"]
    assert differences.keys() == DATA["edits"].keys() | set(DATA["other"])
    assert differences["missing_field"] == differences["non_object"] == 9
    assert 9 not in dict(original) and 9 < original[-1][0]
    assert original[0][1] != original[-1][1]
    assert differences["reordered"] == differences["empty_list_and_zero_count"] == original[0][0]
    assert WANT["invalid"] == "invalid_response" and WANT["recovery"] == "same_run"
    assert not any(WANT["effects"].values())
