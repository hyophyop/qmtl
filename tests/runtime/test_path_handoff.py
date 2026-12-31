"""One independent dispatch journal across a change to the recorded receive paths."""

from copy import deepcopy
from dataclasses import replace
import sqlite3

import pytest

from qmtl_runtime.deployment import Deployment
from qmtl_runtime.dispatch import Journal, recoverable
from qmtl_runtime.dispatch_path import Attempt
from qmtl_runtime.path_handoff import replay
from qmtl_runtime.subscriptions import Recordings
from qmtl_runtime.transport import Failure, encode
from scripts.dispatch_cases import case, config, prepared, record, request, send, trade

DATA, WANT = case("path_handoff")
HISTORY, SEARCH = case(DATA["basis"])
COMMAND, SEND = case(DATA["command"]["basis"])
EVENTS = DATA["events"]


def plan():
    cut = DATA["cut_us"]
    charges = HISTORY["missing_penalty_us"]
    selected = {k: v for k, v in DATA.items() if k not in {"events", "command", "basis"}}
    return selected | {
        "paths": [[i, 1] for i in HISTORY["paths"]], "minimum": HISTORY["minimum"],
        "events": [[i, cut - charges, cut, delays] for i, delays in enumerate(HISTORY["prefix_us"], 1)],
        "max_age_us": HISTORY["max_age_us"], "penalty_us": charges,
    }


def test_first_copy_survives_rerouting_but_retired_arrivals_cannot_claim_a_new_id():
    frames = replay(plan(), EVENTS)
    for key, field in [("outcomes", "outcome"), ("plans", "plan"), ("occupied", "occupied")]:
        assert [f[field] for f in frames] == WANT[key]
    assert [i for i, _ in frames[0]["target"]] == WANT["before"] == SEARCH["with_required"]
    assert all(f["cost_us"] == SEARCH["with_required_cost_us"] for f in frames)
    assert frames[3]["closing"] == WANT["retired"] and not frames[-1]["closing"]
    assert frames[0]["latest"] == frames[3]["latest"] == frames[4]["latest"]
    assert frames[5]["latest"] == frames[-1]["latest"]
    assert [i for i, _ in frames[-1]["target"]] == WANT["after"]
    assert frames[-1]["issued"] == WANT["issued"] and frames[-1]["used"] == WANT["used"]
    observed = []
    for frame in frames:
        if frame["outcome"] == "selected":
            hit = frame["latest"]
            observed.append([hit["quote"]["u"], hit["connection"], hit["generation"],
                             hit["received_us"], frame["expires_us"]])
        assert not frame["trade"] and frame["selected"] == len(observed)
    assert observed == WANT["picks"]
    duplicate = ["quote", 1024, 7, 2, 1024, EVENTS[-1][-1]]
    expired = replay(plan(), EVENTS + [duplicate])[-1]
    assert not expired["fresh"] and expired["expires_us"] == 1024 and expired["selected"] == 2


def test_each_committed_prefix_recovers_without_an_extra_charge_or_stale_generation(engine):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        key = {"op": "path_handoff", "run": "spot"}
        answers = replay(plan(), EVENTS)
        for i, event in enumerate(EVENTS):
            body = key | dict(plan=plan(), request=f"k{i}", event=event)
            owner = Recordings(db, engine)
            before = owner.handle(body)
            assert before == dict(total=i + 1, frame=answers[i], cache="append")
            restarted = Recordings(db, engine)
            assert restarted.handle(key) == before | {"cache": "replay"}
            assert restarted.handle(body) == before | {"cache": "replay"}
            with pytest.raises(Failure, match="request_conflict"):
                restarted.handle(body | {"plan": plan() | {"ttl_us": 22}})
            with pytest.raises(Failure, match="request_conflict"):
                restarted.handle(body | {"event": ["close", 1010, 5, 1]})
        db.execute("update subscription_log set event=x'00' where pos=2")
        with pytest.raises(Failure, match="invalid_checkpoint"):
            restarted.handle(key)
    finally:
        db.close()


def test_path_replay_remains_local_when_recorded_evidence_fills_the_buffer():
    # Each quote fits one control event. The prefix plus the plan would
    # exceed one transport request, but path selection runs inside the owner.
    key = dict(op="path_handoff", run="bad-input")
    event = EVENTS[0][:-1] + [""]
    event[-1] = "x" * (8192 - len(encode(event)))
    assert len(encode(event)) == 8192

    def no_transport(*args, **kwargs):
        pytest.fail("local path replay called the kernel")

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        owner = Recordings(db, no_transport)
        for index in range(256):
            result = owner.handle(key | dict(plan=plan(), request=f"q{index}", event=event))
            assert result["frame"]["outcome"] == "invalid"
        assert result["total"] == 256
        with pytest.raises(Failure, match="buffer_limit"):
            owner.handle(key | dict(request="next", event=EVENTS[0]))
        restored = Recordings(db, no_transport).handle(key)
        assert restored == result | {"cache": "replay"}
    finally:
        db.close()


def test_selection_cost_does_not_borrow_future_observations():
    for field, alternative in [
        ("required", [8, 8]), ("method", "other"), ("minimum", 7), ("target", 9),
        ("paths", [[1, 1]] * 8), ("paths", [[1]]), ("ttl_us", True), ("events", []),
    ]:
        with pytest.raises(Failure):
            replay(plan() | {field: alternative}, EVENTS)
    later = deepcopy(plan())
    later["events"][0][2] += 1
    with pytest.raises(Failure):
        replay(later, EVENTS)
    for malformed in [
        ["limit", 1000, [], 8], ["join", 999, 7, 1], ["quote", 1000, 5, 1, 1001, {}],
        ["prepare", 1001, 5, 1, 7, False], ["publish", 1003, {}],
    ]:
        with pytest.raises(Failure, match="invalid_input"):
            replay(plan(), [malformed])
    with pytest.raises(Failure, match="buffer_limit"):
        replay(plan(), [EVENTS[0]] * 257)


def test_no_preparation_before_required_reserves_and_a_fresh_generation():
    initial = plan()
    for key, values in initial["limits"].items():
        limits = initial["limits"] | {key: [values[0] - 1, *values[1:]]}
        frame = replay(initial | dict(limits=limits), EVENTS[:2])[-1]
        assert not frame["opening"] and frame["used"]["attempts"] == 0
    assert replay(initial | dict(exploratory=False), EVENTS[:2])[-1]["outcome"] == "fixed_target"
    for row, reason in [
        (["prepare", 1001, 8, 1, 7, 2], "required"),
        (["prepare", 1001, 5, 1, 7, 1], "retired"),
        (["prepare", 1011, 5, 1, 7, 2], "expired"),
    ]:
        held = replay(initial, [row])[-1]
        assert held["outcome"] == reason and held["plan"] == 1 and not held["opening"]


def test_abort_expires_the_candidate_and_keeps_control_and_attempt_debits():
    candidate = EVENTS[3]
    close = ["close", 1012, 7, 2]
    for action, reason in [
        (["abort", 1004, 7, 2], "aborted"),
        (["limit", 1004, "slots", 7], "headroom"),
        (["quote", 1011, *candidate[2:]], "expired"),
    ]:
        frames = replay(plan(), EVENTS[:3] + [action, close, close])
        assert frames[3]["outcome"] == reason and frames[3]["closing"] == ["p7g2"]
        assert frames[3]["occupied"] == 7
        assert frames[-1]["plan"] == 1 and frames[-1]["used"] == WANT["used"]
        assert frames[-2]["occupied"] == frames[-1]["occupied"] == 6
        assert frames[-1]["issued"] == WANT["issued"]


def test_an_unjoined_invalid_or_retired_copy_cannot_cause_switch_or_change_expiry():
    quote = EVENTS[3][-1]
    warm = EVENTS[:2] + [
        ["quote", 1001, 7, 2, 1001, quote],
        ["join", 1002, 7, 1],
        ["join", 1002, 7, 2],
        ["quote", 1003, 7, 2, 1001, quote],
        ["quote", 1004, 7, 1, 1004, quote],
        ["quote", 1005, 7, 2, 1004, quote | {"B": "0"}],
        ["quote", 1006, 7, 2, 1005, quote | {"s": "OTHER"}],
        ["quote", 1007, 7, 2, 1006, quote | {"u": 40}],
    ]
    frames = replay(plan(), warm)
    assert [f["outcome"] for f in frames[2:]] == [
        "waiting_subscription", "retired", "joined", "waiting_subscription", "retired",
        "invalid", "invalid", "stale",
    ]
    assert all(f["plan"] == 1 and f["expires_us"] == 1015 for f in frames)
    switch = replay(plan(), [*warm, ["quote", 1010, 7, 2, 1009, EVENTS[5][-1]]])[-1]
    assert switch["outcome"] == "switched_selected" and switch["plan"] == 2
    assert switch["selected"] == 2 and switch["expires_us"] == 1029


def test_conflicting_first_copy_quarantines_before_switch():
    bad = [*EVENTS[3][:-1], EVENTS[3][-1] | {"B": "2"}]
    frames = replay(plan(), [*EVENTS[:3], bad, EVENTS[4]])
    assert frames[-2]["outcome"] == "conflict" and frames[-2]["closing"] == ["p7g2"]
    assert frames[-1]["conflict"] == 41 and frames[-1]["selected"] == 1
    assert frames[-1]["plan"] == 1 and not frames[-1]["fresh"] and frames[-1]["outcome"] == "held"


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_receiver_and_executor_restart_independently_across_switch(tmp_path, kernel_path, mode):
    send_data = COMMAND["send"]
    first = send_data["durable_consumption"]
    proof = Attempt(first["command"], 5, "new", first["path"], 7, 1, first["attempt"])
    issue = request(send_data["command"], send_data["reservation_units"])
    expected = WANT["command"]
    journal = tmp_path / "account"
    with Deployment(tmp_path / "host", kernel_path, mode=mode, diagnostics=True) as deployment:
        def operate(**extra):
            return deployment.operate("dag", dict(op="path_handoff", run="spot", **extra))

        with pytest.raises(Failure, match="unauthorized"):
            deployment.client().call(dict(op="path_handoff", run="spot"))
        with pytest.raises(Failure, match="unauthorized"):
            deployment._channel("dag").call(dict(op="path_handoff", run="spot"))

        for n, event in enumerate(EVENTS):
            answer = operate(plan=plan(), request=f"k{n}", event=event)
            assert answer["frame"]["outcome"] == WANT["outcomes"][n]
            if n == 1:
                with Journal(journal, kernel_path, config(), create=True) as executor:
                    record(executor, prepared(issue))
                    assert executor.apply("open", send(issue), attempt=proof).outbound
                    pending = executor.read()
                    assert pending.issued[0].account_reserved == expected["reserved"]
            if n in (1, 3, 6):
                deployment.stop("dag", crash=True)
                deployment.start("dag")
                assert operate() == answer | {"cache": "replay"}
                with Journal(journal, kernel_path, config()) as executor:
                    later = replace(proof, generation=8, connection=send_data["on_restart"]["available_path"])
                    retry = executor.apply("open", send(issue), attempt=later)
                    assert retry.duplicate and retry.outbound is None
                    assert recoverable(retry.frame)["action"] == expected["action"]
                    assert executor.read() == pending
        with Journal(journal, kernel_path, config()) as executor:
            for i, (_, _, key, units) in enumerate(send_data["late_fills"]):
                executor.apply(f"late{i}", trade(issue, 6 + i, units, key))
            final = executor.read()
            assert len(final.issued) == expected["consumptions"]
            assert final.issued == pending.issued
            assert final.frames[-1]["reserved"] == SEND["send"]["remaining_units"]
            assert final.frames[-1]["used"] == SEND["send"]["unique_filled_units"]
