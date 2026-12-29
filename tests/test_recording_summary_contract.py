"""Reconstruct campaign counts and net amounts from price and ledger fixtures only."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"


def fixture(file):
    return json.loads((ROOT / file).read_bytes())


SPEC = fixture("recording_summary.json")
DATA, WANT = SPEC["input"], SPEC["expected"]
CASES = WANT["cases"]
POLICY = fixture("campaign.json")["input"]


def test_the_replayed_plan_and_the_recorded_prefix_are_independent():
    source = fixture(DATA["pair"])
    ledger = source["expected"]
    prefix = DATA["prefix"]
    assert prefix == ledger["closed_at"]
    updates = source["input"]["events"]
    ids = [(order, key) for _, order, _, key, _ in updates if isinstance(order, str)]
    assert len(ids) == 2 and len(set(ids)) == ledger["new_fills"] == 1
    entries = ledger["postings"]
    plans = [(i, command) for i, op, command, *_ in entries if op in ("new", "amend")]
    assert [k for _, k in plans] == [k for k, *_ in ledger["orders"]]
    assert [row[2] for row in entries if row[1] == "fill"] == [ids[0][1]]
    before = [len(plans), len(set(ids))]
    for name in ("draft", "active"):
        assert CASES[name] == [*before, 0, 0, 0, 0, None, None, None]
    for name, status in (("first", "first_record"), ("pending", "account")):
        _, fills, held, *_ = ledger[status]
        assert held > 0
        assert CASES[name] == [*before, fills, 0, 0, held, None, None, None]
    simulated = sum(row <= prefix for row, _ in plans)
    commands, fills, held, _, _, _, net, _ = ledger["closed_account"]
    assert commands == simulated and held == 0 and net == ledger["attribution"]["reconciled"]
    assert CASES["closed"] == CASES["settled"] == [
        commands, fills, fills, 0, 0, held, net, None, None
    ]


def test_cancellation_and_reservation_are_distinct_from_attribution():
    config = fixture(DATA["single"])["input"]["definitions"]["B"]
    rules = config["decision"]
    market, minimum, maximum, ceiling, size = DATA["quotes"]
    assert [market] == config["markets"]
    assert [minimum, maximum, ceiling, size] == [
        rules[k] for k in ("minimum", "maximum", "ceiling", "lots")
    ]
    first, last = DATA["openings"]
    assert minimum <= first[-1] - first[-2] <= maximum
    _, when, cumulative = DATA["release"]
    assert cumulative == 0
    assert CASES["sibling"] == [2, 0, 0, 0, 0, 0, None, None, None]
    assert CASES["cancel"] == [2, 0, 0, 1, 0, size, None, None, None]
    # An open sibling temporarily removes confirmation from a completed run.
    assert CASES["shared"] == [*CASES["closed"][:5], size, None, None, None]
    for name, quote in (("zero", last), ("loss", DATA["negative"])):
        assert first[2] < quote[2] < when and quote[-1] - quote[-2] < minimum
        opening = fixture(DATA["pair"])["input"]["opening"]
        net = opening * (quote[-2] - first[-2]) * POLICY["unit"]
        assert CASES[name] == [2, 0, 0, 1, 1, 0, net, None, None]
    assert CASES["loss"][6] < CASES["zero"][6] == 0 < CASES["settled"][6]


def test_absence_and_zero_keep_different_wire_types():
    assert CASES["missing"] == [None, None, 0, 0, 0, 0, None, None, None]
    assert CASES["empty"] == [0, 0, 0, 0, 0, 0, None, None, None]
    assert CASES["evaluation"] is None
    assert len(set(WANT["columns"])) == 9
    for values in CASES.values():
        if values is not None:
            assert len(values) == 9 and values[7:] == [None, None]
            assert all(v is None or type(v) is int for v in values)
    assert all(case in CASES for case, *_ in DATA["edits"].values())
    assert WANT["effects"] == dict(submissions=0, resumes=0, trades=0)
    assert WANT["recovery"] == "same_run" and WANT["invalid"] == "invalid_response"
