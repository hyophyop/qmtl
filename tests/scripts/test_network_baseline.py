"""Keep the first missed boundary separate from each stage's own cost."""

import json

import pytest

from scripts.network_baseline import BUDGET, OUTPUT, POINTS, Trace, reports, timeline


def test_first_crossing_uses_the_original_deadline():
    trace = Trace(
        "normal",
        "1",
        0,
        40,
        (100, 120, 130, 150, BUDGET, BUDGET, BUDGET + 1, BUDGET + 300, BUDGET + 399),
    )
    assert trace.first == "executor"
    assert trace.durations[-3:] == (1, 299, 99)
    assert sum(trace.durations) == trace.elapsed[-1]
    assert Trace("normal", "1", 0, 0, (BUDGET,) * len(POINTS)).first == "on_time"


@pytest.mark.parametrize("values", [(-1,) * 9, (1,) * 8, (1,) * 8 + (0,), (1,) * 8 + (True,)])
def test_invalid_cuts_cannot_explain_a_miss(values):
    with pytest.raises(ValueError):
        Trace("normal", "1", 0, 40, values)


def test_control_population_comes_from_schedule():
    row = dict(
        load="normal",
        base=100,
        lanes={},
        arm=dict(name="1"),
        unavailable=[],
        repeat=0,
        recording=dict(rows=[]),
    )
    with pytest.raises(ValueError, match="missing or repeated"):
        list(timeline(row))


def test_separate_recordings_identify_the_same_first_control_by_stage():
    expected = json.loads(OUTPUT.read_bytes())
    assert dict(reports()) == expected
    first = expected["confirmation"]["overall"]
    assert (first["scheduled"], first["unavailable"], first["required"]) == (570, 15, 555)
    assert first["first"] == dict(
        journal=378, commit=28, apply=125, receive=16, select=1, executor=3, record=4
    )
    anchor = first["witnesses"]["journal"]
    assert list(anchor["cumulative_us"][k] for k in POINTS) == [
        2922,
        2994,
        3766,
        3774,
        3967,
        4057,
        4097,
        9666,
        9795,
    ]
    assert [
        expected[name]["overall"]["first"]["journal"] for name in ("processing", "concurrent")
    ] == [407, 397]
    for run in expected.values():
        assert sum(v["required"] for v in run["loads"].values()) == run["overall"]["required"]
        assert sum(run["overall"]["first"].values()) == run["overall"]["required"]
