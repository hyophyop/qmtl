"""Audit refused replies, restored reads and paired timing records without network I/O."""

import json
from pathlib import Path

ARCHIVE = Path("verification/m44-comparison-state")
SPEC = json.loads(Path("contracts/fixtures/comparison_state.json").read_bytes())
CASES = SPEC["input"]["cases"]
INVALID = SPEC["expected"]["invalid"]


def records(name):
    return [json.loads(line) for line in (ARCHIVE / f"{name}.jsonl").read_bytes().splitlines()]


def test_full_and_projected_histories_refused_without_retries():
    refused = 2 * len(SPEC["input"]["reports"])
    assert records("replay-initial") == records("replay-checked")
    for version in ("previous", "checked", "installed"):
        installed = version == "installed"
        rows = records("installed" if installed else f"replay-{version}")
        previous = version == "previous"
        if not installed:
            outcome = "accepted" if previous else INVALID
            assert rows.pop(0) == {"history": {outcome: len(SPEC["input"]["histories"])}}
        assert len(rows) == 4
        assert {(r["language"], r["asynchronous"]) for r in rows} == {
            (lang, mode) for lang in ("python", "rust") for mode in (True, False)
        }
        for row in rows:
            assert row["stage"] == "comparison_state" and row["trade"] is False
            assert row["lookups"] == 2 * len(CASES)
            assert row["normal"] == 4 * len(CASES)
            assert row["comparisons"] == row["normal"] + refused
            expected = {"accepted": 20, INVALID: refused - 20} if previous else {INVALID: refused}
            assert row["altered"] == expected
            assert (row["request_bytes"], row["response_bytes"]) == (
                (7239, 335582) if installed else (7239, 336824)
            )


def test_first_and_simplified_code_agree_at_field_boundaries():
    rows = records("sweep-initial")
    assert rows == records("sweep-checked")
    assert [row["case"] for row in rows] == list(CASES)
    for section, total, rejected in (("reports", 1130, 1085), ("histories", 8225, 7577)):
        parts = [row[section] for row in rows]
        assert sum(p["observations"] for p in parts) == total
        assert sum(p[INVALID] for p in parts) == rejected
        for part in parts:
            assert part["unchanged"] + part["different"] + part[INVALID] == part["observations"]
            assert len(bytes.fromhex(part["digest"])) == 32


def test_same_inputs_and_payloads_in_both_orders():
    traffic = {}
    witnesses = dict(slot="ahead", units="numeric_seed", late="seed_convergence", window=None)
    for version in ("initial", "checked", "checked-r", "fresh-initial", "fresh", "fresh-r"):
        rows = records(version)
        assert [r["case"] for r in rows] == list(witnesses)
        for row in rows:
            case = row["case"]
            assert row["rows"] == SPEC["expected"]["first"][case][0]
            assert row["witness"] == witnesses[case]
            if row["witness"]:
                assert SPEC["input"]["reports"][row["witness"]][0] == case
            assert row["reverse"] is version.endswith("-r")
            assert (row["groups"], row["replays"]) == (384, 2048)
            size = row["traffic"]
            assert size["connections"] == 1 and size["request_body"] == 117
            assert size["http_total"] > size["request_body"] + size["response_body"]
            assert traffic.setdefault(case, size) == size
            for phase in ("client", "combined", "rust"):
                assert len(row[phase]) == 2
                for t in row[phase]:
                    assert 0 < t["p50_ns"] <= t["p95_ns"] <= t["p99_ns"]
                    assert t["p99_ns"] <= t["max_ns"] <= t["total_ns"]
    assert {k: v["response_body"] for k, v in traffic.items()} == dict(
        slot=1525, units=1202, late=1513, window=842
    )
