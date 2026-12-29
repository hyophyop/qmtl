"""Cross-check every reader and measurement against the published run-row cases."""

import json
from pathlib import Path


ARCHIVE = Path("verification/m43-run-rows")
CASES = json.loads(Path("contracts/fixtures/run_rows.json").read_bytes())
COUNTS = CASES["expected"]["counts"]


def records(name):
    return [json.loads(line) for line in (ARCHIVE / f"{name}.jsonl").read_bytes().splitlines()]


def test_all_readers_refuse_corruption_and_recover_without_writes():
    for name in ("restored-previous", "restored-checked", "installed"):
        rows = records(name)
        assert len(rows) == 4
        assert {(r["language"], r["asynchronous"]) for r in rows} == {
            (lang, asynchronous) for lang in ("python", "rust") for asynchronous in (True, False)
        }
        for row in rows:
            assert row["changes"] == 0 and row["trade"] is False
            if name == "installed":
                assert row["stage"] == "run_rows"
                assert (row["prefixes"], row["contradictions"]) == (18, 108)
                assert (row["additional_refusals"], row["restored"]) == (12, 6)
                expected = (150, 8415, 3232542)
            else:
                altered = row["altered"]
                assert sum(altered.values()) == 2 * len(CASES["input"]["edits"])
                if name == "restored-checked":
                    assert altered == {"invalid_response": 60}
                else:
                    assert altered["accepted"] == 54
                    assert altered.get("invalid_input", 0) == (2 if row["language"] == "python" else 0)
                expected = (84, 4719, 1762299)
            assert (row["lookups"], row["request_bytes"], row["response_bytes"]) == expected


def test_same_field_decisions_after_simplification():
    initial = records("sweep-initial")
    assert initial == records("sweep-checked")
    assert {(r["case"], r["action"]) for r in initial} == {
        (case, action) for case in COUNTS for action in ("evaluate", "simulate")
    }
    assert sum(r["observations"] for r in initial) == 12430
    assert sum(r["accepted"] for r in initial) == 648
    assert sum(r["shapes"] for r in initial) == 42
    for row in initial:
        assert len(bytes.fromhex(row["digest"])) == 32


def test_same_payloads_and_negative_lot_witness_in_every_pair():
    # Elapsed times depend on the host. Only check the structure and units of the summaries.
    sizes = {}
    for run in ("initial", "checked", "checked-r", "repeat", "repeat-r"):
        for language, groups in (("py", 192), ("rust", 384)):
            data = records(f"{language}-{run}")
            assert {r["case"]: r["rows"] for r in data} == {**COUNTS, "review": 6}
            for row in data:
                case = row["case"]
                assert row["groups"] == groups and row["reverse"] == run.endswith("-r")
                witness = ["accepted", "invalid_response"] if case in COUNTS else None
                assert row.get("altered_lots") == witness
                traffic = row.get("traffic", row)
                assert traffic["request_body"] == 56
                assert sizes.setdefault(case, traffic["response_body"]) == traffic["response_body"]
                if language == "py":
                    assert row["replays"] == 4096 and traffic["connections"] == 1
                    phases = (row["roundtrip"], row["validation"])
                else:
                    phases = (row,)
                for phase in phases:
                    for side in ("before", "checked"):
                        t = phase[side]
                        assert 0 < t["p50_ns"] <= t["p95_ns"] <= t["p99_ns"]
                        assert t["p99_ns"] <= t["max_ns"] <= t["total_ns"]
    assert sizes == {"amount": 10703, "pair": 8103, "window": 67915, "review": 11422}
