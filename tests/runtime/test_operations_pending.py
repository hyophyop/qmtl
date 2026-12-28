"""Result acceptance is a pure decision over an immutable call and the owner's clock."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from qmtl_runtime.invocations import Accepted, Pending
from qmtl_runtime.transport import Failure, encode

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


def test_transition_prefix_matches_complete_document_at_every_restart_cut():
    from qmtl_runtime.checkpoint import Transitions, prefix

    rows = [
        dict(
            event=e,
            private=dict(version=i, values={"previous": i % 2 == 0}),
            calls=[{"key": "u\\n한글", "received": n}],
        )
        for i, (e, _, n, *_) in enumerate(DATA["books"])
    ]
    plain = [dict(event=row["event"], calls=row["calls"]) for row in rows]
    for batch, private in [(rows, True), (plain, False)]:
        for start in range(len(batch) + 1):
            current = Transitions("job", batch[:start], private=private)
            assert current.marker() == prefix("job", batch[:start])
            for n in range(start, len(batch)):
                current.append(encode(batch[n]))
                assert current.marker() == prefix("job", batch[: n + 1])


@pytest.mark.parametrize("private", [False, True])
def test_over_limit_batch_cannot_change_the_prefix(monkeypatch, private):
    from qmtl_runtime import checkpoint

    row = {"private": {"version": 0, "values": {}}} if private else {"command": None}
    wire = ["transitions@1", "job", [row]] if private else [row]
    monkeypatch.setattr(checkpoint, "LIMIT", len(encode(wire)))
    current = checkpoint.Transitions("job", [], private=private)
    current.append(encode(row))
    marker = current.marker()
    assert marker == checkpoint.prefix("job", [row])
    with pytest.raises(Failure, match="message_limit"):
        current.append(encode(row))
    assert current.marker() == marker


def test_committed_receipts_match_the_original_transition_at_both_boundaries():
    from qmtl_runtime.operation_journal import match, replies

    pending = Pending.read(REQ)
    for when in (REQ["opened"], REQ["deadline"]):
        accepted = pending.receive(dict(REQ, result=WANT["matched"], received=when))
        evidence = accepted.evidence()
        assert pending.verifies(evidence)
        for changed in [
            None,
            [],
            {},
            dict(evidence, key="other"),
            dict(evidence, extra=1),
            dict(evidence, arguments=[True, True, 9]),
            dict(evidence, operation=["desk.confirm_bid", 2, "confirm_bid", 1]),
            dict(evidence, received=True),
            dict(evidence, received=REQ["opened"] - 1),
            dict(evidence, received=REQ["deadline"] + 1),
            dict(evidence, result=[1, WANT["matched"][1]]),
            dict(evidence, result=[True, ["bid", "sell", 4, 1]]),
            *[{k: v for k, v in evidence.items() if k != missing} for missing in evidence],
        ]:
            assert not pending.verifies(changed)
            if isinstance(changed, dict):
                try:
                    rebuilt = match((pending,), replies((pending,), [changed]))
                except Failure:
                    continue
                assert encode([changed]) != encode(rebuilt)
        evidence["arguments"].clear()
        evidence["operation"].clear()
        assert pending.verifies(accepted.evidence())


def test_partial_matching_cannot_emit_another_invocations_state():
    from qmtl_runtime.operation_journal import match

    first = Pending.read(REQ)
    other = Pending.read(dict(REQ, key="C2"))
    one = dict(REQ, received=19, result=WANT["matched"])
    two = dict(one, key="C2", received=20)
    with pytest.raises(Failure, match="recovery_required"):
        match((first, other), [one, one, dict(two, received=23)])
    responses = [dict(one, received=23), two, one, dict(one, received=21)]
    assert [r["received"] for r in match((first, other), responses)] == [19, 20]
