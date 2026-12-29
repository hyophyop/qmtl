"""Recover first state differences from the independent single-run ledgers."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / "contracts/fixtures"


def fixture(name):
    return json.loads((ROOT / name).read_bytes())


CASE = fixture("comparison_state.json")
DATA = CASE["input"]
FIRST = CASE["expected"]["first"]


def test_state_edits_hold_initial_values_until_the_first_write():
    states = fixture("state_edit.json")
    expected = states["expected"]
    count = len(expected["version"])
    left = dict(version=expected["version"][0], values=dict(previous=expected["previous"][0]))
    right = dict(
        version=left["version"], values=dict(left["values"], armed=expected["armed"][0])
    )
    assert FIRST["slot"] == [count, 1, left, right]
    assert FIRST["none"] == [count, 1, left, None]
    assert DATA["stateless"]["updates"] == []
    bars = fixture("bar_age.json")["input"]
    original = dict([bars["slot"]])
    edited = original | dict([states["input"]["new_slot"]])
    assert DATA["advance"]["at"][0] < bars["events"][0][2]
    assert FIRST["seeds"] == [
        count + 1, 1, dict(version=0, values=original), dict(version=0, values=edited)
    ]
    # The replaced update first affects the next decision, one row later.
    row = expected["first_change"]["replace_only"] - 1
    assert DATA["late_initial"] == [bars["slot"][0], not bars["slot"][1]]
    assert expected["version"][0] == 1
    version = expected["version"][row - 1]
    invalid = DATA["reports"]["seed_convergence"][2]
    assert invalid["row"] == row
    assert invalid["left"]["version"] == invalid["right"]["version"] == 1 < version
    assert FIRST["late"] == [
        count, row, dict(version=version, values=dict(previous=True)),
        dict(version=version, values=dict(previous=expected["previous"][row - 1])),
    ]


def test_distinct_tick_updates_and_an_identical_long_recording():
    amount = fixture("amount_state.json")["expected"]
    version, flag, clip, held, last, trail = amount["states"][0]
    values = dict(
        armed=flag, clip=["lots", clip], held=["lots", held],
        last=["ticks", last], trail=["ticks", trail],
    )
    edited = dict(values, trail=["ticks", amount["edited_trail"][0]])
    assert FIRST["units"] == [
        len(amount["states"]), 1, dict(version=version, values=values),
        dict(version=version, values=edited),
    ]
    assert FIRST["window"] == [
        fixture("run_rows.json")["expected"]["counts"]["window"], None, None, None
    ]
    assert set(FIRST) == set(DATA["cases"])
    assert all(n == 0 for n in CASE["expected"]["effects"].values())
