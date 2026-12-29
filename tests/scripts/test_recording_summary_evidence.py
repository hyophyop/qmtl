"""Check the archived SDK decisions, scope and paired timing records offline."""

import json
from pathlib import Path

ARCHIVE = Path("verification/m46-recording-summary")
SPEC = json.loads(Path("contracts/fixtures/recording_summary.json").read_bytes())
CASES = SPEC["expected"]["cases"]
READERS = {(lang, mode) for lang in ("python", "rust") for mode in (True, False)}


def records(name):
    path = ARCHIVE / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def readers(name):
    samples = records(name)
    assert len(samples) == len(READERS)
    assert {(r["language"], r["asynchronous"]) for r in samples} == READERS
    for r in samples:
        assert r["trade"] is False and r["changes"] == 0
    assert len({(r["lookups"], r["request_bytes"], r["response_bytes"]) for r in samples}) == 1
    return samples


def test_reopening_waiting_and_recovering_against_both_formats():
    count = len(CASES)
    normals = count * 3 + sum(row is not None for row in CASES.values())
    edits = SPEC["input"]["edits"]
    altered = {(v, name) for name in edits for v in ("current", "earlier")}
    altered.remove(("earlier", "missing_recording"))
    for path in ("wait", "reopen"):
        altered.update((path, name) for name in CASES)
    refusals = len(altered)
    for key, errors in (("replay", refusals), ("related", 2 * (count + 20))):
        reference = readers(f"{key}-previous")
        checked = readers(f"{key}-checked")
        assert checked == readers(f"{key}-initial")
        for old, new in zip(reference, checked, strict=True):
            for field in ("language", "asynchronous", "lookups", "request_bytes", "response_bytes"):
                assert old[field] == new[field]
            assert old["outcomes"] == dict(normal=normals, accepted=errors - 1, timeout=1)
            assert len(set(old["accepted"])) == len(old["accepted"]) == errors - 1
            if key == "replay":
                accepted = {tuple(k.split(".")) for k in old["accepted"]}
                assert accepted == altered - {("wait", "active")}
            assert new["outcomes"] == dict(normal=normals, invalid_response=errors)
            assert new["accepted"] == [] and new["lookups"] == count + errors + normals
    for row in readers("installed"):
        assert row["stage"] == "recording_summary"
        assert row["restored"] == count and row["normal"] == normals
        assert row["refusals"] == refusals and row["lookups"] == count + refusals + normals


def test_one_handle_preserves_the_ledger_across_both_restarts_and_stop():
    # Candidate, approval, activation and first order. Each service then goes
    # through restart, verification, recheck and recovery. Finally, two stop
    # observations distinguish the instruction from its completed withdrawal.
    observations = 4 + 2 * 4 + 2
    for row in readers("restarts"):
        assert row["stage"] == "recording_restarts" and row["observations"] == observations
        assert row["outcomes"] == 4 * observations + 3
        assert row["lookups"] == row["outcomes"] + 1
        assert row["refusals"] == observations + 1


def test_original_summary_producers_keep_their_own_fields():
    for version, count in (("m15", 0), ("m27", len(CASES) - 1)):
        for row in readers(f"history-{version}"):
            assert row["recording"] == count and row["lookups"] == 5 * len(CASES)
            assert row["outcomes"] == dict(normal=2 * len(CASES), invalid_response=2 * len(CASES))
            assert row["accepted"] == []


def test_simplification_preserves_individual_boundary_outcomes():
    earlier = records("sweep-previous")
    current = records("sweep-initial")
    assert current == records("sweep-checked")
    assert [r["case"] for r in current] == [k for k, values in CASES.items() if values is not None]
    assert sum(r["observations"] for r in current) == 16330
    for old, new in zip(earlier, current, strict=True):
        assert old["case"] == new["case"] and old["observations"] == new["observations"]
        assert 0 < new["accepted"] <= old["accepted"] <= new["observations"]
        assert len(bytes.fromhex(new["digest"])) == 32


def test_timing_pairs_have_matching_cost_boundaries_and_response_volumes():
    sizes = {}
    for prefix in ("", "rebuild/"):
        check_timings(prefix, sizes)
    check_timings("extended/", sizes)


def check_timings(prefix, sizes):
    extended = prefix == "extended/"
    for lang in ("python", "rust"):
        comparisons = ["checked", "simplify"]
        if not extended:
            comparisons.append("initial")
            if lang == "python":
                comparisons.append("scalar")
        groups = 384 if lang == "python" else 768
        for pair in comparisons:
            for order in ("forward", "reverse"):
                samples = records(f"{prefix}{lang}-{pair}-{order}")
                assert [r["case"] for r in samples] == ["draft", "pending", "settled", "zero"]
                for r in samples:
                    assert r["language"] == lang and r["reverse"] == (order == "reverse")
                    assert r["groups"] == (2048 if extended else groups)
                    assert (r.get("replays") == (4096 if extended else 2048)) == (lang == "python")
                    prior = "accepted" if pair in ("initial", "checked") else "invalid_response"
                    assert r["mutated"] == [prior, "invalid_response"]
                    size = r["request_body"], r["response_body"]
                    assert size == sizes.setdefault(r["case"], size)
                    assert 0 < size[0] < size[1]
                    for k in ("api", "validation") if lang == "python" else ("api",):
                        for version in ("before", "checked"):
                            v = r[k][version]
                            assert 0 < v["p50_ns"] <= v["p95_ns"] <= v["p99_ns"]
                            assert v["p99_ns"] <= v["max_ns"] <= v["total_ns"]
