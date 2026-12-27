"""Independent synthetic witnesses. No live transports, clocks, SDKs or runtime imports."""

import json
from decimal import Decimal
from itertools import combinations
from pathlib import Path


def fixture(name):
    body = json.loads(
        (Path("contracts/fixtures") / f"{name}.json").read_text(), parse_float=Decimal
    )
    return body["input"], body["expected"]


def pulses(sizes, minimum, labels):
    active = False
    signals = []
    commands = []
    for value, k in zip(sizes, labels, strict=True):
        now = value >= Decimal(minimum)
        signals.append(now)
        if active != now:
            commands.append([k, "new" if now else "cancel"])
            active = now
    return signals, commands


def test_spot_two_forms_do_not_prove_continuity_or_equivalence():
    example, want = fixture("network_channels")
    source, proof = example["binance"], want["binance"]
    book = {
        int(k): tuple(Decimal(data[field]) for field in ("b", "B", "a", "A"))
        for k, data in source["json"].items()
    }
    binary = {}
    for k, raw in source["sbe_hex"].items():
        body = bytes.fromhex(raw)
        assert body[:8] == bytes.fromhex("3200112701000000")
        assert body[58:] == b"\x07BTCUSDT"
        assert int.from_bytes(body[8:16], "little") == 1700000000000000 + int(k)
        assert int.from_bytes(body[16:24], "little") == int(k)
        assert body[24:26] == b"\xfe\xfd"
        binary[int(k)] = tuple(
            Decimal(int.from_bytes(body[i : i + 8], "little")) / scale
            for i, scale in zip((26, 34, 42, 50), (100, 1000, 100, 1000), strict=True)
        )
    first = {"json": {}, "sbe": {}}
    stale = []
    duplicates = []
    for kind, u, g, received, checked in source["owner_order"]:
        assert checked >= received
        if g != source["generation"]:
            stale.append(u)
        elif u in first[kind]:
            duplicates.append(u)
        else:
            first[kind][u] = received
    assert stale == proof["stale_generation"] and duplicates == proof["duplicates"]
    for kind, quotes in (("json", book), ("sbe", binary)):
        assert list(first[kind]) == proof[kind]
        assert list(first[kind].values())[-1] + source["ttl_us"] == proof["last_expiry_us"][kind]
        series = [quotes[u][1] for u in first[kind]]
        assert pulses(series, source["minimum_bid"], first[kind]) == (
            proof["signals"][kind],
            proof["commands"][kind],
        )
    a, b = first.values()
    both = sorted(a.keys() & b.keys())
    assert [k for k in both if book[k] == binary[k]] == proof["same"]
    assert [k for k in both if book[k] != binary[k]] == proof["conflict"]
    assert [k for k in both if a[k] == b[k]] == proof["tied"]
    assert sorted(a.keys() - b.keys()) == proof["only_json"]
    assert sorted(b.keys() - a.keys()) == proof["only_sbe"]
    assert not proof["every_event"] and not proof["substitute"]


def test_matching_top_is_not_source_identity_or_trading_readiness():
    example, want = fixture("network_channels")
    source, proof = example["predict"], want["predict"]
    top = [event["data"] for event in source["top"]]
    full = [event["data"] for event in source["full"]]
    assert all("updateTimestampMs" not in event for event in top)
    assert proof["top_source_time_us"] == [None, None]
    assert [e["updateTimestampMs"] * 1000 for e in full] == proof["full_source_time_us"]
    assert proof["same_source_events"] == 0
    assert [
        a["bestBid"] == b["bids"][0] and a["bestAsk"] == b["asks"][0]
        for a, b in zip(top, full, strict=True)
    ] == proof["same_top_projection"]
    assert all(len(book["bids"]) > 1 for book in full) and not any(proof["same_depth"])
    for channel, sizes in (
        ("top", [e["bestBid"][1] for e in top]),
        ("full", [e["bids"][0][1] for e in full]),
    ):
        assert pulses(sizes, source["minimum_bid"], [1, 2]) == (
            proof["signals"][channel],
            proof["commands"][channel],
        )
    assert [
        all((subscription, status_current, book, grant))
        and status == "REGISTERED"
        and trading == "OPEN"
        for subscription, status_current, status, trading, book, grant in source["readiness"]
    ] == proof["matching_ready"]
    assert not proof["every_event"] and not proof["substitute"]


def test_prefix_only_subset_and_later_missing_event():
    data, want = fixture("path_experiments")
    pool = data["paths"]

    def score(paths):
        return sum(min(row[k - 1] for k in paths) for row in data["prefix_us"])

    assert [score(set(pool) - {k}) - score(pool) for k in pool] == want["loss_if_removed_us"]
    subsets = list(combinations(pool, data["target"]))
    eligible = [s for s in subsets if set(data["required"]) <= set(s)]
    assert [len(subsets), len(eligible)] == want["combinations"]
    for group, key in ((subsets, "best_six"), (eligible, "with_required")):
        cost, selected = min((score(s), list(s)) for s in group)
        assert selected == want[key] and cost == want[f"{key}_cost_us"]
    arrivals = [
        min((row[k - 1] for k in selected if row[k - 1] is not None), default=None)
        for row in data["suffix_us"]
    ]
    charge = sum(t if t is not None else data["missing_penalty_us"] for t in arrivals)
    assert (
        dict(
            arrivals_us=arrivals,
            misses=arrivals.count(None),
            charged_us=charge + data["preparation_us"] + data["overlap_cost_us"],
        )
        == want["required_suffix"]
    )


def test_recheck_does_not_turn_synthetic_gains_into_field_evidence():
    data, want = fixture("path_experiments")
    reserve = data["reserved"]
    result = []
    for plan, generation, age, active, limit, attempts, control, recovered, joined, valid in data[
        "recheck"
    ]:
        spare = (
            limit - active > reserve["slots"]
            and attempts > reserve["attempts"]
            and control > reserve["control"]
        )
        if not (plan and generation and age <= data["max_age_us"] and spare and recovered):
            result.append("hold")
        elif not joined:
            result.append("prepare")
        else:
            result.append("switch" if valid else "wait")
    assert result == want["recheck"]
    assert [all(row[:6]) and row[6] > 0 for row in data["address"]] == want["address_candidate"]
    assert ["unmeasured" for _ in data["targets"]] == want["field_evidence"]
    assert not want["automatic_application"]
