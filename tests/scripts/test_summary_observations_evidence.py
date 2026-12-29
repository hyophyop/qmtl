"""Cross-check the saved run observations and paired timings without network access."""

import json
from pathlib import Path

ARCHIVE = Path("verification/m45-summary-observations")
SPEC = json.loads(Path("contracts/fixtures/summary_observations.json").read_bytes())
INPUT = SPEC["input"]
INVALID = SPEC["expected"]["invalid"]


def records(name):
    return [json.loads(line) for line in (ARCHIVE / f"{name}.jsonl").read_bytes().splitlines()]


def test_both_summary_formats_and_all_four_installed_clients():
    actions, edits = len(INPUT["actions"]), {**INPUT["edits"], **INPUT["prefix_edits"]}
    runs = actions * len(INPUT["recordings"])
    per_format = actions * len(edits)
    valid = runs + 2 * actions * len(INPUT["prefix_edits"])
    assert records("replay-initial") == records("replay-checked") == records("replay-selected")
    for name in ("replay-previous", "replay-checked", "installed"):
        samples = records(name)
        assert len(samples) == 4
        assert {(s["language"], s["asynchronous"]) for s in samples} == {
            (lang, mode) for lang in ("python", "rust") for mode in (False, True)
        }
        for sample in samples:
            assert sample["lookups"] == 4 * runs + valid + 2 * per_format
            assert sample["trade"] is False and sample["changes"] == 0
            traffic = (sample["request_bytes"], sample["response_bytes"])
            if name == "installed":
                assert traffic == (10207, 2776308)
                assert sample["stage"] == "summary_observations"
                assert sample["contradictions"] == 2 * per_format
                assert sample["additional_refusals"] == 2 * runs
                assert sample["prefixes"] == valid and sample["restored"] == runs
                continue
            assert traffic == (10207, 2793224)
            accepted = sample["accepted_by_field"]
            counts = sample["altered"]
            assert counts["original_or_prefix"] == valid + 3 * runs
            assert counts[INVALID] + sum(accepted.values()) == 2 * per_format
            assert all(v == actions and k.split(".")[1] in edits for k, v in accepted.items())
            if name == "replay-previous":
                earlier = sum(v for k, v in accepted.items() if k.startswith("earlier."))
                assert earlier == 54
                assert counts["accepted"] == sum(accepted.values()) == (
                    74 if sample["language"] == "python" else 106
                )
                assert accepted["current.request"] == actions
            else:
                assert "accepted" not in counts and accepted == {}


def test_identical_in_order_at_row_and_summary_boundaries():
    rows = records("sweep-checked")
    assert rows == records("sweep-initial")
    assert [(r["action"], r["case"]) for r in rows] == [
        (action, case) for action in INPUT["actions"] for case in INPUT["recordings"]
    ]
    assert sum(r["observations"] for r in rows) == 16748
    assert sum(r["accepted"] for r in rows) == 976
    assert all(len(bytes.fromhex(r["digest"])) == 32 for r in rows)


def test_same_traffic_and_observations_in_each_timing_order():
    cases = {"amount": (13, 10703), "pair": (10, 8103), "window": (96, 67915), "review": (6, 11422)}
    traffic = {}
    for version in ("initial", "checked", "checked-r", "fresh-initial", "fresh", "fresh-r"):
        for language in ("python", "rust"):
            runs = records(f"{language}-{version}")
            assert [run["case"] for run in runs] == list(cases)
            for run in runs:
                case = run["case"]
                assert run["reverse"] is version.endswith("-r")
                assert run["altered_request"] == ["accepted", INVALID]
                if language == "python":
                    size = run["traffic"]
                    assert (run["groups"], run["replays"]) == (192, 4096)
                    assert size["connections"] == 1 and size["http_total"] > size["response_body"]
                    assert traffic.setdefault(case, size) == size
                    timings = (run["roundtrip"], run["validation"])
                else:
                    size = run
                    assert run["groups"] == 384
                    timings = (run,)
                assert size["request_body"] == 56
                assert (run["rows"], size["response_body"]) == cases[case]
                for phase in timings:
                    for key in ("before", "checked"):
                        t = phase[key]
                        assert 0 < t["p50_ns"] <= t["p95_ns"] <= t["p99_ns"]
                        assert t["p99_ns"] <= t["max_ns"] <= t["total_ns"]


def test_previous_summary_functions_keep_their_own_readiness_decision():
    for revision, changes, size in (("6ff6b535", 4, 1228455), ("784ef47d", 2, 1231615)):
        rows = records(f"historical-{revision}")
        assert len(rows) == 4
        assert {(r["language"], r["asynchronous"]) for r in rows} == {
            (lang, mode) for lang in ("python", "rust") for mode in (True, False)
        }
        for row in rows:
            assert row["altered"] == {"original_or_prefix": 50, INVALID: 20}
            assert row["different_ready"] == changes and row["accepted_by_field"] == {}
            assert row["lookups"] == 80 and row["changes"] == 0 and row["trade"] is False
            assert (row["request_bytes"], row["response_bytes"]) == (4495, size)


def test_rust_summary_work_is_separate_from_http_and_the_server():
    cases = ["amount", "pair", "window", "review"]
    for key in ("component", "component-rebuilt"):
        rows = records(key)
        assert [(r["case"], r["reverse"]) for r in rows] == [
            (case, reverse) for case in cases for reverse in (False, True)
        ]
        for row in rows:
            assert row["input_bytes"] == row["output_bytes"] == 0 and row["groups"] == 5000
            for variant in ("previous", "initial", "checked", "quote", "edges"):
                t = row[variant]
                assert 0 < t["p50_ns"] <= t["p95_ns"] <= t["p99_ns"]
                assert t["p99_ns"] <= t["max_ns"] <= t["total_ns"]
    originals = records("rust-checked")
    for version in ("selected", "helper", "rebuilt"):
        for order in ("forward", "reverse"):
            runs = records(f"rust-{version}-{order}")
            assert [r["case"] for r in runs] == cases
            for row, original in zip(runs, originals, strict=True):
                assert row["groups"] == 1536 and row["reverse"] is (order == "reverse")
                for field in ("rows", "request_body", "response_body", "altered_request"):
                    assert row[field] == original[field]
                for label in ("before", "checked"):
                    t = row[label]
                    assert 0 < t["p50_ns"] <= t["p95_ns"] <= t["p99_ns"]
                    assert t["p99_ns"] <= t["max_ns"] <= t["total_ns"]
