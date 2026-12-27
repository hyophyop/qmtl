"""Reconstruct timing from sealed events. No service, network or wall-clock assertions."""

from copy import deepcopy
from pathlib import Path

import pytest

from scripts import ready_history, ready_trial, sdk_check
from scripts.action_report import read
from scripts.latency_metrics import Outcome, population
from scripts.ready_metrics import Cut, backlog, costs
from scripts.ready_report import ARMS, plan, summarize
from scripts.ready_trial import EXPECTED, SPEC

ROOT = Path("verification/m9-dispatch")
CYCLE = {**SPEC, "cycles": 1}


def test_original_decisions_have_one_first_miss():
    finding = ready_history.historic(Path("verification/m7-product/load/actions.json.gz"))
    assert finding["buckets"] == {
        "record": dict(earlier=1083, last_apply=264, met=51, first=7, last=3),
        "socket": dict(earlier=1068, last_apply=280, met=57, first=3),
    }
    for label, sample in (("earlier", 0), ("last_apply", 2), ("first", 121), ("last", 377)):
        assert finding["examples"][label]["sample"] == sample


def test_deadline_and_backlog_use_release_not_the_start_of_service():
    # Two more releases while the first transaction waits. A fourth release is
    # causally gated on the second completion and starts the next interval.
    first = Cut(1, 100, 104, 114, None, None, [])
    second = Cut(2, 105, 117, 119, 120, 121, [])
    third = Cut(1, 121, 129, 134, None, None, [])
    assert backlog([first, second, third]) == dict(
        peak=3, peak_to_empty=29, last_lag=13, max_wait=12
    )
    assert costs([second], 16)[:2] == (16, "met")
    for limit, phase in ((11, "queue"), (12, "apply"), (14, "first"), (15, "last")):
        elapsed, crossed, parts = costs([second], limit)
        assert sum(parts.values()) == elapsed == 16 and crossed == phase


def test_absence_stays_in_the_denominator():
    sent = Outcome("replace", 8_000_000, None, True)
    absent = Outcome("new", None, None, False)
    partial = Outcome("cancel", None, None, True)
    group = population([sent, absent, partial])
    assert group["denominator"] == 3 and group["n"] == 1
    assert group["unissued"] == group["pending"] == 1
    assert EXPECTED["missed_if_absent"] and group["missed"] == 2


@pytest.fixture(scope="module")
def cycle():
    raw = read(ROOT / "raw.json.gz")
    recording = raw["dispatch"]
    recording["samples"] = recording["samples"][: len(list(plan(CYCLE)))]
    sdk = raw["sdk"]
    sdk["samples"] = sdk["samples"][: len(sdk_check.ORDER[0])]
    return raw


@pytest.mark.parametrize(
    "change",
    [
        "revision",
        "load",
        "sink",
        "durability",
        "order",
        "missing",
        "count",
        "duplicate",
        "gap",
        "release",
        "body",
        "partial",
        "clock",
        "commit",
        "byte",
        "absent",
        "deadline",
        "probes",
    ],
)
def test_measured_pair_is_complete_or_invalid(cycle, change):
    data = deepcopy(cycle["dispatch"])
    rows = data["samples"]
    row = next(r for r in rows if r["slot"][2:] == ["normal", "ready"])
    cut = next(c for c in row["cuts"] if c[0] == 3)
    match change:
        case "revision":
            data["versions"]["m8"]["revision"] = "0" * 40
        case "load":
            row["load1"] = -1
        case "sink":
            row["wire"] = "0" * 64
        case "durability":
            row["flags"][1] = 1
        case "order":
            rows[:2] = reversed(rows[:2])
        case "missing":
            rows.pop()
        case "count":
            cut[0] = True
        case "duplicate":
            row["cuts"].insert(0, cut)
        case "gap":
            row["cuts"].remove(cut)
        case "release":
            cut[1] = cut[2] + 1
        case "body":
            data["versions"]["current"]["cases"]["hedge"]["frames"][0]["reserved"] += 1
        case "partial":
            cut[5] = None
        case "clock":
            cut[2] = cut[3]
        case "commit":
            cut[6][-1][2] = cut[4] + 1
        case "byte":
            cut[6][1][4] += 1
        case "absent":
            cut[4] = cut[5] = None
        case "deadline":
            data["budgets"]["replace"] += 1
        case "probes":
            cut[6].pop()
    with pytest.raises(ValueError):
        summarize(data, CYCLE, EXPECTED)


@pytest.mark.parametrize(
    "change",
    ["writer", "order", "body", "reply", "clock", "calls", "load", "answer", "interval", "headers"],
)
def test_sdk_read_and_background_writer_are_independent(cycle, change):
    data = deepcopy(cycle["sdk"])
    rows = data["samples"]
    full = next(row for row in rows if row["mode"] == "full")
    first = full["spans"][0]
    match change:
        case "writer":
            full["writes"].pop()
        case "order":
            rows.reverse()
        case "body":
            first[3][0][4] += 1
        case "reply":
            first[3][2][4] += 1
        case "clock":
            first[0] = first[1]
        case "calls":
            full["spans"].pop()
        case "load":
            full["load"][0] = -1
        case "answer":
            full["answers"][0] = "0" * 64
        case "interval":
            full["writes"][1][0] = full["start"]
        case "headers":
            first[3][1][1] = first[3][0][1] - 1
    with pytest.raises(ValueError):
        sdk_check.check(data, sdk_check.ORDER[:1])


def test_sealed_results_and_all_decision_populations():
    result = ready_trial.verify(ROOT)
    for load in ("original", "normal", "burst"):
        for arm, condition in ARMS.items():
            for sink in SPEC["sinks"]:
                group = result["dispatch"][load][arm][sink]
                required = group["decisions"]["required"]
                assert required["denominator"] == required["n"] == 352
                assert required["missed"] == 352 - group["crossings"]["required"].get("met", 0)
                counts = group["counts"]
                assert counts["events"] == 2528 and counts["commands"] == 416
                assert counts["commits"] == (
                    2048 if condition.batch and load != "original" else 2528
                )
                for comparison in group["paired"].values():
                    values = comparison["required"]
                    assert sum(values[k] for k in ("faster", "same", "slower")) == 352
    for group in result["sdk"]["groups"].values():
        assert group["all"]["n"] == 864


def ms(ns):
    return f"{ns / 1_000_000:.3f}"


def timings(stats):
    return " / ".join(ms(stats[k]) for k in ("p50", "p99", "max"))


def misses(stats):
    return f"{stats['missed']} ({stats['miss_fraction']:.1%})"


def table_rows(results):
    """Use denominators from the checked intervals, including late and partial actions."""

    def row(*items):
        return "| " + " | ".join(map(str, items)) + " |"

    actions, waits, pairs, stages, queries = [], [], [], [], []
    for load in ("original", "normal", "burst"):
        arms = results["dispatch"][load]
        for sink in SPEC["sinks"]:
            prior = arms["previous"][sink]
            ready = arms["ready"][sink]
            for name in ("required", *EXPECTED["required_per_sink"]):
                a, b = prior["decisions"][name], ready["decisions"][name]
                actions.append(
                    row(
                        load,
                        sink,
                        name,
                        a["denominator"],
                        timings(a),
                        misses(a),
                        timings(b),
                        misses(b),
                    )
                )
            for label in ("previous", "ready"):
                group = arms[label][sink]
                m = group["metrics"]
                waits.append(
                    row(
                        load,
                        sink,
                        label,
                        m["peak"]["max"],
                        ms(m["peak_to_empty"]["p50"]),
                        ms(m["max_wait"]["max"]),
                        ms(m["last_lag"]["p50"]),
                        ms(m["ready_to_done"]["p50"]),
                        ms(m["through_replay"]["p50"]),
                    )
                )
                p = group["phase_ns"]
                c = group["counts"]
                stages.append(
                    row(
                        load,
                        sink,
                        label,
                        ms(p["queue"]["p50"]),
                        ms(p["kernel"]["p50"]),
                        ms(p["commit"]["p50"]),
                        c["before_last"],
                        c["after_last"],
                        c["commit_alone_late"],
                        c["kernel_alone_late"],
                    )
                )
            for label, ref in (
                ("ready", "previous"),
                ("ready", "single"),
                ("previous", "previous_plain"),
                ("ready", "ready_plain"),
                ("process_wal", "previous"),
            ):
                current = arms[label][sink]
                comparison = current["paired"][ref]["required"]
                pairs.append(
                    row(
                        load,
                        sink,
                        label,
                        ref,
                        ms(comparison["delta_ns"]["p50"]),
                        comparison["faster"],
                        comparison["slower"],
                        ms(comparison["delta_ns"]["max"]),
                    )
                )
    for mode in ("idle", "full", "process_wal"):
        s = results["sdk"]["groups"][mode]
        queries.append(
            row(
                mode,
                s["all"]["n"],
                timings(s["all"]),
                timings(s["headers"]),
                ms(s["cpu"]["p50"]),
                s.get("coincident", {}).get("n", 0),
                ms(s["drain"]["p50"]),
            )
        )
    return dict(actions=actions, waits=waits, pairs=pairs, stages=stages, queries=queries)


@pytest.mark.parametrize("locale", ["ko", "en"])
def test_report_and_documents_use_the_same_observations(locale):
    import json

    results = json.loads((ROOT / "observed.json").read_bytes())["results"]
    text = Path(f"docs/{locale}/verification/dispatch.md").read_text()
    for rows in table_rows(results).values():
        assert "\n".join(rows) in text
