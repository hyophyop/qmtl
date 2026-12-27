"""Arithmetic, observation cuts and reply selection independent of both SDKs."""

import json
from copy import deepcopy
from fractions import Fraction
from math import floor
from pathlib import Path

ROOT = Path("contracts/fixtures")
SOURCE = json.loads((ROOT / "strategy_authoring.json").read_bytes())
CASE = json.loads((ROOT / "operations.json").read_bytes())
INPUT = CASE["input"]
WANT = CASE["expected"]


def test_signed_cases_only_round_down():
    for key, denom in (("half", 2), ("third", 3)):
        assert [floor(Fraction(x, denom)) for x in INPUT["floor"]] == WANT[key]
        assert all(d * denom <= n < (d + 1) * denom for n, d in zip(INPUT["floor"], WANT[key], strict=True))
    original = SOURCE["input"]["operation"]
    assert [floor(Fraction(x - y, 2)) for x, y in original["spreads_ticks"]] == SOURCE["expected"]["operation"]["edge_ticks"]


def test_aligned_prices_at_the_primary_cut_only():
    peer = None
    seen = set()
    values, intentions = [], []
    for market, seq, at, bid, ask in INPUT["books"]:
        edge = None
        if (market, seq) in seen:
            result = "duplicate"
        elif market == "Y":
            peer = (at, ask - bid)
            result = "no_trigger"
        elif peer and peer[0] == at:
            edge = floor(Fraction(ask - bid - peer[1], 2))
            result = "bid" if edge >= 0 else "empty"
        else:
            result = "unavailable"
        seen.add((market, seq))
        values.append(edge)
        intentions.append(result)
    assert intentions == WANT["intents"]
    assert values == WANT["edge"]


def test_only_the_first_valid_response_before_or_at_the_deadline_commits():
    pending = INPUT["pending"]
    replies = []
    for field, value in INPUT["changes"]:
        response = deepcopy(pending) | {"result": WANT["matched"], "received": 18}
        where, sep, name = field.partition(".")
        if sep:
            response[where][name] = value
        else:
            response[field] = value
        replies.append(response)
    commits = []
    for reply in replies:
        observed = reply.pop("received")
        result = reply.pop("result")
        correct = reply == pending and pending["opened"] <= observed <= pending["deadline"]
        valid = result == [True, ["empty"]] and type(result[0]) is bool
        commits.append(int(correct and valid or any(commits)))
    assert commits == WANT["commits_after"]
    assert INPUT["changes"][commits.index(1)] == ["received", pending["deadline"]]
    calls = SOURCE["expected"]["handler"]["calls"]
    assert len(calls) == WANT["calls"]
    assert [row[0] for row in calls if row[-1] == "bid"] == WANT["confirmed"]
    assert WANT["missing_calls"] == SOURCE["expected"]["handler"]["calls_with_missing_history"]


def test_same_time_precedes_branch_selection_and_placement_cost_is_not_latency():
    revision = 0
    primary = []
    other = None
    for market, seq, at, _, _ in INPUT["books"][:4]:
        if market == "Y":
            other = at
        elif not primary or primary[-1][1] != seq:
            revision += int(other == at)
            primary.append([market, seq, revision])
    assert primary == WANT["outside_branch"]
    assert WANT["placements"] == [[place, 1, int(place == "worker"), None] for place in ("local", "worker")]
