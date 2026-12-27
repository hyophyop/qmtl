"""Shared checks for the first divergence on a recording and its coverage."""

import json

from .strategy_cases import FIXTURES

CASE = json.loads((FIXTURES / "trace_comparison.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def summary(report):
    first = report["first"]
    items = first["decision"], first["private"], first["command"], report["timeline"]
    return [
        report["status"],
        report["aligned"],
        *(item["row"] if item is not None else None for item in items),
    ]


def verify(report, name):
    assert summary(report) == WANT["cases"][name], (name, summary(report))
    if name == "window":
        item = report["first"]["decision"]
        assert item["event"]["seq"] == WANT[name]["seq"]
        assert item["automatic"] == WANT[name]["automatic"]
        for key in ("left", "right"):
            assert item[key] == WANT[name][key]
        command = report["first"]["command"]
        assert [command["left"], command["right"]] == WANT[name]["command"]
    if name == "clock":
        stops = [report["timeline"][k] for k in ("left", "right")]
        assert [[s["automatic"], s["event"]["type"], s["event"]["at"][0]] for s in stops] == WANT[
            name
        ]
    if name in ("modes", "recovered"):
        assert [report[k]["commands"] for k in ("left", "right")] == WANT["modes"]
