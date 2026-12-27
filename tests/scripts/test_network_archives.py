"""Recompute paired deadlines and prevent incomplete captures becoming recommendations."""

import json

import pytest

from scripts import network_adoption, network_encoding, network_recovery, network_report
from scripts.latency_io import digest, wire
from scripts.market_report import read_archive
from scripts.network_baseline import OUTPUT
from scripts.network_probe import ADOPTION, CHOICES

folder = OUTPUT.parent


def stored(name):
    return json.loads((folder / (name + ".json")).read_bytes())


def test_timed_probe_spans_and_denominators():
    result = network_report.calculate(folder / "probe.json.gz")
    assert wire(result) == wire(stored("probe"))
    assert sum(cell["plain"]["control"]["required"] for cell in result["cells"].values()) == 117
    normal = result["cells"]["normal-4"]
    assert (normal["plain"]["first"]["journal"], normal["timed"]["first"]["journal"]) == (21, 24)
    assert normal["workers"]["counts"]["late_commit"] == 12


def test_each_cost_comparison_has_the_same_events_and_eligible_observations():
    result = network_adoption.calculate(folder / "candidates.json.gz")
    assert wire(result) == wire(stored("candidates"))
    for cell in result["cells"].values():
        baseline = cell["measured"]["off"]
        assert set(cell["measured"]) == set(CHOICES)
        assert set(cell["comparisons"]) == set(CHOICES) - {"off"}
        for name, score in cell["comparisons"].items():
            measurement = cell["measured"][name]
            assert measurement["required"] == baseline["required"]
            assert measurement["bytes"]["commands"] == baseline["commands"] * 331
            assert not measurement["misses"] and not measurement["end"]
            assert not score["failed"] or score["decision"] in ("hold", "reject", "observe_only")
            references = {"off", *network_adoption.LEAVE_OUT.get(name, ())}
            if name in network_adoption.CONTROL:
                references.add(network_adoption.CONTROL[name])
            assert set(score["pairs"]) == references
            for readers in score["pairs"].values():
                assert set(readers) == set(baseline["by_reader"])
                assert (
                    sum(row["record_gain_us"]["n"] for row in readers.values())
                    == baseline["required"]
                )
                assert readers["A"]["command_gain_us"]["n"] == baseline["commands"]
                if "B" in readers:
                    assert "command_gain_us" not in readers["B"]


def test_reject_workload_or_build_substitution(monkeypatch):
    _, run = read_archive(folder / "probe.json.gz")
    monkeypatch.setattr(network_report, "inspect_public", lambda *args: ([], {}, {}, "other", []))
    with pytest.raises(ValueError, match="different study"):
        network_report.grouped(run, options=True)
    with pytest.raises(ValueError, match="different source"):
        network_report.grouped(run)
    run["artifact"] = "not-a-build"
    with pytest.raises(ValueError, match="unidentified build"):
        network_report.grouped(run)


def test_supplemental_trials_and_their_cuts():
    network_encoding.verify(stored("encoding"))
    evidence = stored("recovery")
    assert evidence["study"] == digest(ADOPTION.read_bytes())
    rows = evidence["rows"]
    network_recovery.verify(rows)
    with pytest.raises(ValueError):
        network_recovery.verify(rows[:-1])
    rows[-1]["bytes"] = 331
    with pytest.raises(ValueError, match="incorrect recovery"):
        network_recovery.verify(rows)
