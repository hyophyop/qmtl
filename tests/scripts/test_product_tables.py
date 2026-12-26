"""Check the published M7 quantities in both languages against retained observations."""

from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / "verification/m7-product"


def rows(locale):
    text = (ROOT / f"docs/{locale}/verification/product.md").read_text()
    return [
        tuple(cell.strip().strip("`").replace(",", "") for cell in line.split("|")[1:-1])
        for line in text.splitlines()
        if line.startswith("|") and line.endswith("|")
    ]


def number(value, divisor=1, digits=3):
    scaled = Decimal(str(value)) / divisor
    return str(scaled.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def report(name):
    return json.loads((REVIEW / name).read_bytes())


@pytest.mark.parametrize("locale", ["ko", "en"])
def test_first_observation_and_reconciliation_tables(locale):
    tables = rows(locale)
    product = report("observed.json")
    for sdk, label in [("qmtl", "Python"), ("qmtl-rs", "Rust")]:
        result = product["clocks_ms"][sdk]
        clocks = ("installed_ms", "first_mean_ms", "first_diagnosis_ms")
        assert (label, *(number(result[k], 1000) for k in clocks)) in tables
        for mode in "pseudo-distributed", "distributed":
            case = product["pairs"][sdk + "/" + mode]
            timings = ("boot_ms", "first_mean_ms", "reopen_ms", "ack_recovery_ms")
            expected = tuple(number(case[k], digits=2) for k in timings)
            assert (label, mode, *expected, str(case["boundary"])) in tables
    for phase, event in [("stopped", "O8"), ("late", "F8")]:
        orders, fills, reserved, cash, held, fee, _, marked = product["orders"][phase]
        (displayed,) = (r[1:] for r in tables if event in r[0])
        assert tuple(map(int, displayed)) == (orders, fills, reserved, cash, held, fee, marked)
    for stage in "M4", "M5", "M6", "V5", "V6":
        result = report(f"upgrade/{stage}.json")
        (row,) = (r for r in tables if r[0].startswith(stage + " ["))
        assert result["baseline"] in row[0]
        assert row[1:] == (
            str(result["before"]["world"]),
            number(result["interrupted_after_us"], 10**6),
            number(result["restored_us"], 10**6),
        )


def quantiles(sample):
    return " / ".join(number(sample[q], 10**6) for q in ("p50", "p99"))


@pytest.mark.parametrize("locale", ["ko", "en"])
def test_waiting_recovery_and_dispatch_denominators(locale):
    tables = rows(locale)
    data = report("load/observed.json")
    for group, cases in data["cases"].items():
        trials = list(cases.values())
        verdicts = [r["internal"] for r in trials]
        recovery = [r["recovered"] for r in trials if r["recovered"] is not None]
        assert (
            group,
            str(len(trials)),
            str(sum(r["inputs"] for r in trials)),
            str(sum(r["commands"] for r in trials)),
            " / ".join(str(verdicts.count(k)) for k in (True, False, None)),
            str(sum(r["over"] for r in trials)),
            str(max(r["max_waiting"] for r in trials)),
            f"{sum(recovery)} / {len(recovery)}" if recovery else "—",
        ) in tables
    actions = data["actions"]
    full = actions["actions.json.gz"]["full"]
    labels = {
        "required": ("필수 전송", "Required dispatch"),
        "new": ("신규", "New"),
        "amend": ("정정", "Amend"),
        "cancel": ("취소", "Cancel"),
        "replace": ("교체", "Replace"),
        "after_final": ("확정 후 교체", "After finality"),
        "overlap": ("동시 의무 교체", "Overlapping obligations"),
        "hedge": ("헤지", "Hedge"),
        "none": ("주문 없음", "No order"),
        "reject": ("거부", "Rejected"),
        "conflict": ("예약 충돌", "Reservation conflict"),
        "withdrawn": ("철회로 차단", "Withdrawal block"),
    }
    for name, (ko, en) in labels.items():
        file, socket = (full[sink][name] for sink in ("record", "socket"))
        assert file["n"] == socket["n"]
        expected = (
            str(file["n"]),
            quantiles(file),
            str(file["missed"]),
            quantiles(socket),
            str(socket["missed"]),
        )
        assert ((ko if locale == "ko" else en), *expected) in tables, name
    for policy, sinks in actions["paired.json.gz"].items():
        for sink, summary in sinks.items():
            required = summary["required"]
            assert (
                sink,
                policy,
                f"{required['missed']} / {required['n']}",
                number(required["p50"], 10**6),
                number(required["p99"], 10**6),
            ) in tables


@pytest.mark.parametrize("locale", ["ko", "en"])
def test_placement_holds_are_outside_the_later_deadline_denominator(locale):
    tables = rows(locale)
    for order, counts in report("index.json")["evidence"]["placements"].items():
        evaluated = counts["keep"] + counts["prepare"]
        assert evaluated + counts["hold"] == 36
        assert (
            order,
            str(counts["keep"]),
            str(counts["prepare"]),
            str(counts["hold"]),
            f"{counts['late']} / {evaluated}",
            str(counts["positive"]),
        ) in tables


@pytest.mark.parametrize("locale", ["ko", "en"])
def test_first_overrun_uses_the_last_byte_of_the_expected_command(locale):
    import gzip

    from scripts.latency_inputs import LOAD, normal

    tables = rows(locale)
    cases = report("load/observed.json")["cases"]
    expected = normal()
    for group in ("first", "reverse"):
        for path in ("normal-direct", "normal-python", "normal-rust"):
            raw = REVIEW / "load" / group / (path + ".json.gz")
            run = json.loads(gzip.decompress(raw.read_bytes()))
            assert run["quotes"] == list(range(len(expected.schedule))) and not run["blocked"]
            assert dict(run["expected"]) == expected.required
            misses = []
            completions = []
            for index, sample in enumerate(run["samples"]):
                (consumer,) = sample["consumers"]
                command = expected.required.get(index)
                assert bool(consumer["writes"]) == bool(command)
                name, action = command[:2] if command else ("none", "none")
                decision = consumer["decision"]
                end = consumer["writes"][-1]["last"] if command else decision
                assert max(end, consumer["log"]) <= consumer["end"] <= sample["end"]
                completions.append(consumer["end"] - sample["receipt"])
                if end - sample["receipt"] > LOAD["internal_us"][action] * 1000:
                    times = (sample["reading"], decision, end)
                    misses.append(
                        (str(index), name, *(number(t - sample["receipt"], 10**6) for t in times))
                    )
            role = cases[group][path]["roles"]["A"]
            assert len(misses) == role["missed"]
            first = misses[0] if misses else ("—",) * 5
            name = group + "/" + path
            n = len(completions)
            assert n == role["samples"] == 200
            late = f"{len(misses)} / {n}"
            assert (name, late, *first) in tables
            through_log = sorted(completions)
            assert (
                name,
                number(through_log[(99 * n - 1) // 100], 10**6),
                number(through_log[-1], 10**6),
                f"{sum(elapsed > 5_000_000 for elapsed in through_log)} / {n}",
                late,
            ) in tables


@pytest.mark.parametrize("locale", ["ko", "en"])
def test_paired_comparison_includes_drains_and_actual_payloads(locale):
    tables = rows(locale)
    report_cost = report("cost/observed.json")
    for label, build in [("A", "base"), ("B", "candidate")]:
        for sink, metric in report_cost[build]["required"].items():
            counts = (str(metric[key]) for key in ("n", "unissued", "pending", "missed"))
            assert (label, sink, *counts) in tables
    for group, transfers, count, quantities in (
        (report_cost, "pipe", "calls", ("event_ns", "drain_ns", "verified_ns")),
        (report_cost["study"], "body", "requests", ("call_ns", "drain_ns")),
        (report_cost["study"], "admissions", "requests", ()),
    ):
        for label, build in [("A", "base"), ("B", "candidate")]:
            measured = group[build][transfers]
            sizes = [str(measured[k]) for k in (count, "sent", "received", "total")]
            assert any(r[1:] == (label, *sizes) for r in tables)
        for name in quantities:
            left, right = group["base"][name], group["candidate"][name]
            assert left["n"] == right["n"]
            pairs = group["cycles"]
            improved = sum(p["base"][name]["p50"] > p["candidate"][name]["p50"] for p in pairs)
            values = (
                str(left["n"]),
                quantiles(left),
                quantiles(right),
                f"{improved} / {len(pairs)}",
            )
            assert any(r[1:] == values for r in tables)


@pytest.mark.parametrize("locale", ["ko", "en"])
@pytest.mark.parametrize("section", ["followup", "dispatch"])
def test_separate_followup_intervals_and_both_latency_quantiles(locale, section):
    tables = rows(locale)
    extra = report("index.json")["evidence"][section]
    if section == "dispatch":
        for label, build in [("A", "base"), ("B", "candidate")]:
            for sink, metric in extra["required"][build].items():
                counts = (str(metric[key]) for key in ("n", "unissued", "pending", "missed"))
                assert (label, sink, *counts) in tables
    for key, seen in extra["intervals"].items():
        lower = seen["lower"]
        assert (
            key,
            str(seen["base"]["n"]),
            quantiles(seen["base"]),
            quantiles(seen["candidate"]),
            f"{lower['p50']} / {lower['p99']}",
        ) in tables
