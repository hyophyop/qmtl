"""Result acceptance is a pure decision over an immutable call and the owner's clock."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from qmtl_runtime.invocations import Accepted, Pending
from qmtl_runtime.transport import Failure

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "operations.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
BASE = json.loads((ROOT / "strategy_authoring.json").read_bytes())
REQ = DATA["pending"]


def test_first_matching_response_is_the_only_commit():
    current = Pending.read(REQ)
    commits = []
    for (field, value), expected in zip(DATA["changes"], WANT["commits_after"], strict=True):
        reply = deepcopy(dict(REQ, received=18, result=WANT["matched"]))
        if "." in field:
            key, inner = field.split(".")
            reply[key][inner] = value
        else:
            reply[field] = value
        later = current.receive(reply)
        if later is not current:
            commits.append(later)
        current = later
        assert len(commits) == expected
    assert isinstance(current, Accepted)
    assert current.evidence()["received"] == REQ["deadline"]
    assert current.evidence()["result"] == WANT["matched"]


def test_original_authoring_example_and_early_boundary():
    current = Pending.read(REQ)
    commits = 0
    for row, expected in zip(
        BASE["input"]["pending"]["replies"],
        BASE["expected"]["pending"]["commits_after"],
        strict=True,
    ):
        key, event, state, build, scope = row
        candidate = dict(
            REQ,
            key=key,
            cut=dict(REQ["cut"], event=event, state=state),
            build=build,
            scope=scope,
            received=REQ["opened"],
            result=WANT["matched"],
        )
        after = current.receive(candidate)
        commits += int(after is not current)
        assert commits == expected
        current = after
    assert isinstance(current, Accepted)


@pytest.mark.parametrize(
    "mod",
    [
        {"cut": {}},
        {"run": False},
        {"arguments": [1, True, 4]},
        {"arguments": [False, True, True]},
        {"deadline": 16},
        {"scope": "X.sell"},
        {"opened": True},
        {"operation": ["bad", "v1"]},
    ],
)
def test_bad_pending_never_becomes_a_validated_call(mod):
    with pytest.raises(Failure):
        Pending.read(dict(REQ, **mod))


def test_mutations_cannot_change_captured_values_or_committed_receipt():
    candidate = deepcopy(dict(REQ, received=22, result=WANT["matched"]))
    raw = deepcopy(REQ)
    pending = Pending.read(raw)
    raw["cut"]["state"] = 5
    first = pending.receive(candidate)
    assert isinstance(first, Accepted)
    for k in ("received", "result", "opened", "cut", "arguments", "scope"):
        damaged = deepcopy(candidate)
        damaged.pop(k)
        assert pending.receive(damaged) is pending
    candidate["result"][0] = False
    first.evidence()["result"][0] = False
    assert first.evidence()["result"] == WANT["matched"]
    assert pending.receive(dict(candidate, extra=3)) is pending
    assert pending.receive(dict(candidate, received=True)) is pending
