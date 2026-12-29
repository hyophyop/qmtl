"""Derive the registration cases without importing the SDK or the runtime."""

from fractions import Fraction
from hashlib import sha256
import json
from math import floor
from pathlib import Path

CASES = Path(__file__).resolve().parents[1] / "contracts/fixtures"
CASE = json.loads((CASES / "operation_bindings.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def desired(previous, current, lots):
    order = ["bid", "buy", DATA["price"], lots] if previous and current else ["empty"]
    return [current is True, order]


def vectors(calculation, parameter):
    if calculation == "floor_div":
        return [[[x], floor(Fraction(x, parameter))] for x in DATA["ticks"]]
    observed = calculation == "confirm_observed"
    rows = []
    for previous in (False, True):
        for current in (False, True):
            arg = ["ready", current] if observed else current
            inputs = [previous, arg, DATA["price"]]
            rows.append([inputs, desired(previous, current, parameter)])
        if observed:
            rows.append([[previous, DATA["missing"], DATA["price"]], [False, ["empty"]]])
    return rows


def test_registration_keeps_the_original_semantics_and_checks():
    programs = json.loads((CASES / "operations.json").read_bytes())["input"]["programs"]
    observed = json.loads((CASES / "optional_input.json").read_bytes())["input"]["observed"]
    assert DATA["programs"] == programs[:2] + [observed]
    for program, results, build in zip(
        DATA["programs"], WANT["results"], WANT["builds"], strict=True
    ):
        _, _, kind, n = program
        checks = vectors(kind, n)
        assert [output for _, output in checks] == results
        wire = json.dumps(["portable@1", kind, n, checks], separators=(",", ":")).encode()
        assert sha256(wire).hexdigest() == build


def test_substituting_a_different_object_changes_the_users_result():
    prior, ready = DATA["both"]
    half = floor(Fraction(DATA["edge"], DATA["programs"][0][3]))
    lots = DATA["programs"][1][3]
    original = [half, desired(prior, ready, lots), desired(prior, ready, lots)]
    changed = [half + 1, desired(prior, ready, lots + 1), desired(prior, None, lots)]
    assert changed == WANT["direct_with_alias"]
    assert all(a != b for a, b in zip(original, changed, strict=True))
    assert WANT["requests_on_rejection"] == 0
