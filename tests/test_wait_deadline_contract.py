"""Read the hand-assigned clock cases independently of clients and transports."""

import json
from pathlib import Path

BASE = Path("contracts/fixtures")
SPEC = json.loads((BASE / "wait_deadline.json").read_bytes())
DATA, WANT = SPEC["input"], SPEC["expected"]
PHASES = ("accepted", "committed", "propagated", "reconciled")


def test_a_single_fresh_sample_is_not_a_zero_duration_network_timeout():
    for name, (limit, stage, start, replies) in DATA["cases"].items():
        if limit == 0:
            duration, status = replies[0]
            assert duration > 0 and start == 0
            result = "timeout" if status == "accepted" and stage is None else status
            assert WANT["cases"][name] == [result, [0]]


def test_only_observations_checked_inside_the_half_open_interval_count():
    assert DATA["cases"].keys() == WANT["cases"].keys()
    for name, (limit, target, now, replies) in DATA["cases"].items():
        if not limit:
            continue
        starts = []
        result = "timeout"
        for cost, status in replies:
            if now >= limit:
                break
            starts.append(now)
            now += cost
            if now >= limit:
                break
            if status not in PHASES or target and PHASES.index(status) >= PHASES.index(target):
                result = status
                break
            now += DATA["poll_gap"]
        assert WANT["cases"][name] == [result, starts], name
        assert all(0 <= start < limit for start in starts)


def test_timeout_and_subsequent_read_retain_the_original_acceptance():
    original = json.loads((BASE / "accepted_run.json").read_bytes())["input"]
    assert DATA["cached"] == "complete" and WANT["cases"]["queued"] == ["timeout", []]
    assert WANT["timeout"] == {
        "stage": "wait",
        "context": {"request_id": original["same"]["id"], "run": original["handle"]},
    }
    assert WANT["next"] == {"op": "lookup", "run": original["handle"]}
    assert original["restored"]["run"] != WANT["next"]["run"]
    assert all(n == 0 for n in WANT["effects"].values())
