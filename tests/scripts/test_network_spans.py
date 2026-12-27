"""A late control belongs to one first boundary even if multiple workers overlap."""

import pytest

from scripts.network_baseline import BUDGET
from scripts.network_spans import analyze


def control():
    t = 8000 + BUDGET
    row = dict(
        load="normal",
        base=8000,
        lanes={},
        recording=dict(rows=[[0, t - 12, t + 1, t + 4, 331, 20]]),
    )

    def part(name, left, right, *sizes):
        return [name, (t + left) * 1000, (t + right) * 1000, 300, *sizes]

    return row, [
        [
            ["control", 0],
            None,
            (t - 14) * 1000,
            (t + 5) * 1000,
            3000,
            [
                part("snapshot", -11, -10),
                part("kernel", -9, -6, 578, 743),
                part("snapshot", -4, -3),
                part("commit", -2, 1),
            ],
        ]
    ]


def test_only_journal_misses_are_subdivided():
    a, b = control(), control()
    b[0]["base"] += 1
    report = analyze([a, b])
    assert report["counts"] == dict(
        control=2, late_commit=1, requested_bytes=1156, returned_bytes=1486
    )
    stats = report["ns"]
    assert stats["control_recheck"]["n"] == 2
    assert stats["control_commit"]["p99"] == 3000
    assert stats["control_after"]["p99"] == 4000


@pytest.mark.parametrize(
    "change",
    ["skip", "overlap", "different", "unmeasured", "traffic", "twice", "bool", "fractional"],
)
def test_cannot_claim_different_work_or_hide_a_missing_stage(change):
    row, spans = control()
    pieces = spans[0][-1]
    match change:
        case "skip":
            pieces.pop()
        case "overlap":
            pieces[1][1] = pieces[0][1]
        case "different":
            spans[0][0][-1] = 20
        case "unmeasured":
            spans.clear()
        case "bool":
            spans[0][0][1] = False
        case "fractional":
            pieces[1][-1] = 743.0
        case "traffic":
            pieces[1].pop()
        case "twice":
            spans += spans
    with pytest.raises(ValueError):
        analyze([(row, spans)])
