"""Exercise version 3 directly across the common Haskell boundary."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from qmtl import Quotes
from qmtl_runtime.catalog import example
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "composition.json").read_text())
DATA = CASE["input"]
WANT = CASE["expected"]
ORIGINAL = json.loads((ROOT / "strategy_authoring.json").read_text())["expected"]


@pytest.fixture(scope="module")
def engine(kernel_path):
    with Kernel(kernel_path) as service:
        yield service


def make(count=30, *, confirm=False, fill=False, timer=False):
    strategy = deepcopy(DATA["strategy"])
    d = strategy["decision"]
    condition = d["output"][1]
    condition[1][2][1][2] = count
    if confirm:
        d["updates"] = [["previous", False, condition]]
        d["output"][1] = ["and@1", ["previous", "previous"], condition]
    if fill:
        strategy["triggers"].append("fill")
    if timer:
        strategy["triggers"].append("timer")
        d.update(ttl_ms=100, expiry=["invalidate", "withdraw"])
    return strategy


def run(engine, strategy, tape=None):
    recording = tape or example(gap=False)

    def execute(mode):
        return engine("strategyReplay", strategy=strategy, recording=recording, evaluation=mode)

    result = execute("reference")
    assert result == execute("incremental")
    return result


@pytest.mark.parametrize("life", [False, True])
def test_old_shape_and_checked_equivalent_share_a_plan(engine, life):
    legacy = Quotes("X", 5, 12, 2, 1, ttl_ms=100 if life else None)
    program = make(60, fill=life, timer=life)
    program["triggers"].reverse()
    program["ports"].reverse()
    assert run(engine, program) == run(engine, legacy.wire())
    assert engine("strategyPlan", strategy=program) == engine(
        "strategyPlan", strategy=legacy.wire()
    )


@pytest.mark.parametrize(
    "count,width,coverage",
    list(zip(DATA["windows"], WANT["widths"], WANT["coverage"], strict=True)),
)
def test_windows_and_holes(engine, count, width, coverage):
    program = make(count)
    rows = run(engine, program)["rows"]
    assert rows[0]["width"] == width
    assert [r["intent"] for r in rows] == ORIGINAL["base" if count > 30 else "short"]
    gap = run(engine, program, example(gap=True))["rows"][0]
    assert ("unavailable" if gap["intent"] == "unavailable" else "ready") == coverage
    if coverage == "unavailable":
        assert gap["missing"] == DATA["selection"]["gap"] and gap["command"] is None


@pytest.mark.parametrize("index,expected", list(enumerate(WANT["invalid_at"])))
def test_diagnose_first_offending_port_even_on_unselected_path(engine, index, expected):
    p = make()
    d = p["decision"]
    kind, value = DATA["invalid_at"][index]
    match kind:
        case "guard":
            d["output"][1] = value
        case "output":
            d["output"] = value
        case "update":
            d["updates"].append(value)
        case "double":
            d["updates"] = [value, value]
        case "inactive":
            d["output"][3] = value
    assert engine("strategyPlan", strategy=p) == {"rejected": expected[0], "port": expected[1]}


def test_simultaneous_slot_updates_and_private_versions(engine):
    p = make(confirm=True)
    p["decision"]["updates"].append(["lag2", False, ["previous", "previous"]])
    tape = example(gap=False)
    tape["events"][1]["at"] = [0, 1, 1]
    replay = run(engine, p, tape)
    rows = replay["rows"]
    assert [[r["intent"], r["private"]["values"]["previous"]] for r in rows] == WANT["confirmed"]
    assert [r["private"]["version"] for r in rows] == WANT["versions"]
    assert [r["private"]["values"]["lag2"] for r in rows] == [False, False, True, True, False, True]
    assert replay["state"]["private"] == rows[-1]["private"]
    assert [
        [r["event"]["seq"], r["bid"], r["lots"]] for r in rows if r["intent"] == "bid"
    ] == ORIGINAL["restored_bids"]
    assert rows[1]["command"] is None and rows[2]["command"][1] == "new"
    assert rows[-1]["command"] is None and rows[-1]["plan"] == "reconcile"


def test_unavailable_writes_are_independent(engine):
    program = make(confirm=True)
    absent = run(engine, program, example(gap=True))["rows"][0]
    assert absent["intent"] == "unavailable" and absent["private"] == {
        "version": 0,
        "values": {"previous": False},
    }
    program["decision"]["updates"].append(["seen", False, ["bool", True]])
    row = run(engine, program, example(gap=True))["rows"][0]
    assert row["private"] == {"version": 1, "values": {"previous": False, "seen": True}}
    assert row["command"] is None and row["intent"] == "unavailable"


@pytest.mark.parametrize("case", ["base", "fill", "timer"])
def test_trigger_contract(engine, case):
    p = make(60, fill=case == "fill", timer=case == "timer")
    tape = example(gap=False)
    for h in tape["history"]:
        h["hlc"][0] = 15
    tape["events"] = (
        tape["events"][:1]
        + [
            dict(
                type="fill",
                market="X",
                order="O8",
                id="F8",
                lots=1,
                at=[10, t, t],
                conditional=False,
            )
            for t in [10, 15]
        ]
        + [dict(type="advance", at=[100] * 3)]
    )
    replay = run(engine, p, tape)
    assert [r["intent"] for r in replay["rows"]] == ORIGINAL["trigger_case"][case]
    assert replay["state"]["inventory"] == ORIGINAL["trigger_case"]["inventory_lots"]
    assert replay["rows"][2]["command"] is None


@pytest.mark.parametrize("strict", [False, True])
def test_strict_and_versus_only_selected_branch(engine, strict):
    p = make()
    s = DATA["selection"]
    select = ["choose", s["when"], s["yes"], s["no"]]
    test = (
        ["and@1", s["when"], ["ge@1", s["no"], s["yes"]]] if strict else ["ge@1", select, s["yes"]]
    )
    p["ports"] = [x for x in p["ports"] if x[0] != "X.inventory"]
    p["decision"]["output"][1] = test
    tape = example(gap=True)
    rows = run(engine, p, tape)["rows"]
    assert [rows[i]["intent"] for i in (0, 3)] == (
        ["unavailable", "unavailable"] if strict else ["bid", "unavailable"]
    )


def test_unselected_overflow_and_selected_fault(engine):
    p = make()
    d = p["decision"]
    bad = ["add@1", ["ticks", 2**63 - 1], ["ticks", 1]]
    guard = ["choose", ["bool", True], d["output"][1], ["ge@1", bad, ["ticks", 0]]]
    d["output"][1] = guard
    assert run(engine, p)["rows"][0]["intent"] == "bid"
    guard[1][1] = False
    with pytest.raises(Failure, match="overflow"):
        run(engine, p)


def test_revisions_cuts_and_independent_windows(engine):
    p = make(confirm=True)
    # One completed minute and 30 completed minutes must not share a result.
    p["decision"]["updates"].append(
        ["narrow", False, ["le@1", ["rangeTicks@1", ["read", "X.minute"], 1], ["ticks", 12]]]
    )
    tape = example(gap=False)
    tape["config"]["policy_end"] = 70000

    def q(i, t):
        return dict(type="quote", seq=i, session="day", market="X", bid=4, ask=9, at=[t] * 3)

    def bar(end, now, revision, high):
        return dict(
            type="bar",
            market="X",
            revision=revision,
            final=True,
            hlc=[high, 3, 15],
            at=[end, now, now],
        )

    tape["events"] = [
        q(41, 0),
        bar(-60000, 1, 2, 16),
        q(42, 1),
        bar(-60000, 2, 3, 15),
        q(43, 3),
        q(44, 59999),
        q(45, 60000),
        bar(60000, 60001, 1, 16),
        q(46, 60001),
    ]
    rows = [row for row in run(engine, p, tape)["rows"] if row["event"]["type"] == "quote"]
    assert [row["width"] for row in rows] == [12, 13, 12, 12, None, 13]
    assert [row["private"]["version"] for row in rows] == [1, 2, 3, 4, 4, 5]
    assert [row["private"]["values"]["narrow"] for row in rows] == [
        True,
        True,
        True,
        True,
        True,
        False,
    ]
    assert [row["intent"] for row in rows] == [
        "empty",
        "empty",
        "empty",
        "bid",
        "unavailable",
        "empty",
    ]
    assert rows[4]["missing"] == 60000


def test_same_time_clock_is_not_an_extra_quote(engine):
    q = example(gap=False)["events"][0]
    clock = dict(type="advance", at=[100] * 3)
    late = {**q, "at": [100] * 3, "seq": 42}
    p = make(timer=True, confirm=True)
    tape = example(gap=False)
    tape["events"] = [q, clock, late, clock]
    before = run(engine, p, tape)["rows"]
    tape["events"] = [q, late, clock, clock]
    after = run(engine, p, tape)["rows"]
    assert [r["intent"] for r in before] == ["empty", "withdraw", "bid", "no_trigger"]
    assert [r["intent"] for r in after] == ["empty", "bid", "no_trigger", "no_trigger"]
    assert [r["private"]["version"] for r in before] == [1, 1, 2, 2]
    assert [r["private"]["version"] for r in after] == [1, 2, 2, 2]


def test_limits_are_applied_to_each_expression(engine):
    p = make(confirm=True)
    term = ["bool", True]
    for _ in range(12):
        term = ["and@1", term, term]
    p["decision"]["updates"].append(["big", False, term])
    assert "rejected" not in engine("strategyPlan", strategy=p)
    p["decision"]["updates"][-1][-1] = ["and@1", term, ["bool", False]]
    assert engine("strategyPlan", strategy=p) == {"rejected": "buffer_limit", "port": "expression"}
