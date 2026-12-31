"""An independent recording cut exercises both the World and executor checks."""

from collections import Counter
from copy import deepcopy
from itertools import product

import pytest

from qmtl_runtime.campaign_lifecycle import lifecycle
from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import case


DATA, WANT = case("campaign_risk")
GOV, EXPECT = case("campaign_governance")
OWNER = DATA["owner"]
AT = DATA["start"]
PROPOSAL = dict(author="writer", account=OWNER["account"], demand=5, ceiling=12, hold=None, proof="sample")
READY = dict(now=AT, owner=True, build=True, read=True, generation="dag1")
CUT = dict(run=OWNER["run"], at_ns=AT, channel=True, prior=True, recovery=True, book=DATA["book"])


def event(history, action, **env):
    return dict(revision=len(history) + 1, env=READY | env, proof=PROPOSAL["proof"], action=action)


def active(expiry=DATA["expires"]):
    history = []
    for action in [
        ["approve", "operator", OWNER["account"], 7, expiry],
        ["activate", "operator"], ["apply"], ["reconcile"],
    ]:
        history.append(event(history, action))
    return history


def assess(engine, history, attempt, *, delay=0, env=None, **changes):
    return engine(
        "campaignGate", proposal=PROPOSAL, history=history,
        env=env or dict(READY, now=AT + delay), risk=dict(CUT, attempt=attempt) | changes,
    )


def tick(n, *, changes=None, **signals):
    return [
        "tick", "operator", n, "digest", changes or [],
        *(signals.get(k, True) for k in ["continuous", "qualified", "ledger", "authority"]),
    ]


def test_world_and_final_checks_have_distinct_reasons(engine):
    actions = DATA["requests"]
    current = active()
    levels = [assess(engine, current, action)["limits"] for action in actions]
    assert [entry["deadline_ns"] for entry in levels] == WANT["deadlines"]
    assert all(r["world"] == r["effect"] == "pass" and not r["trade"] for r in levels)
    for (action, delay, failure), expected in zip(DATA["checks"], WANT["checks"], strict=True):
        fault = {} if failure == "ready" else {failure: False}
        report = assess(engine, current, action, delay=delay, **fault)["limits"]
        assert report["effect"] == expected, (action, delay, failure, report)
        if fault or delay:
            assert report["world"] == "pass"
    for book, free in zip(("book", "after_fill", "after_release"), WANT["exposure_remaining"], strict=True):
        assert assess(engine, current, actions[0], book=DATA[book])["limits"]["remaining"] == free


@pytest.mark.parametrize("flags", tuple(product((False, True), repeat=4)))
def test_combined_holds_preserve_the_repair_and_the_executor_veto(engine, flags):
    signals = ("continuous", "qualified", "ledger", "authority")
    observed = dict(zip(signals, flags, strict=True))
    repair = EXPECT["restored_input" if observed["authority"] else "restored_scope"]
    history = active()
    for cut, observation in enumerate((observed, {}), 1):
        history.append(event(history, tick(cut, **observation)))
        for request, deadline in zip(DATA["requests"], WANT["deadlines"], strict=True):
            write = request[0] in ("expose", "reduce")
            admitted = request[0] != "expose" or all(flags)
            for now, channel, prior, recovery in product(
                (AT, deadline, deadline + 1), (False, True), (False, True), (False, True)
            ):
                report = assess(
                    engine, history, request, delay=now - AT,
                    channel=channel, prior=prior, recovery=recovery,
                )
                assert report["active"] == all(flags)
                if cut == 2 and not all(flags):
                    assert report["reason"] == repair
                result = report["limits"]
                ready = prior and channel and now <= deadline and (recovery or not write)
                assert result["deadline_ns"] == deadline
                assert (result["world"] == "pass") == admitted
                assert (result["effect"] == "pass") == (admitted and ready)
                assert result["trade"] is False


def test_deadline_is_inclusive_but_approval_expiry_is_exclusive(engine):
    short = DATA["short_approval"]
    history = active(short["expires"])
    for now, expected in zip(short["at"], WANT["short_result"], strict=True):
        report = assess(engine, history, ["expose", 1], delay=now - AT)
        assert (report["limits"]["deadline_ns"], report["limits"]["effect"]) == (
            WANT["short_deadline"], expected
        )
        if expected == "expired":
            assert report["reason"] == EXPECT["after_expiry"]
    time = short["expires"]
    history.append(event(history, tick(1), now=time))
    decision = assess(engine, history, ["expose", 1], delay=time - AT)
    assert decision["reason"] == EXPECT["new_tick_after_expiry"]
    assert not decision["active"]
    with pytest.raises(Failure, match="invalid_clock"):
        assess(engine, active(), ["inquire"], at_ns=AT + 1)


def test_malformed_limits_never_issue_a_partial_result(engine):
    for change in [
        {"owned": -1}, {"owned": 5}, {"orders": [["O8", 1, True], ["O8", 1, False]]},
        {"orders": [["O8", 0, False]]}, {"orders": [["O8", 1, 1]]}, {"injected": True},
    ]:
        with pytest.raises(Failure):
            assess(engine, active(), ["expose", 1], book=DATA["book"] | change)
    for action in (["inquire", 1], ["reduce", "O8", 0], ["expose", True], ["reduce", 2, 1]):
        with pytest.raises(Failure):
            assess(engine, active(), action)
    assert assess(engine, active(), ["record"])["limits"]["effect"] == "pass"
    assert assess(engine, active(), ["record"], book={"owned": 2, "charged": 3, "orders": []})[
        "limits"
    ]["effect"] == "outside_approval"


def test_reduction_and_inquiry_survive_holds_and_stops(engine):
    current = active()
    for action, key in [(tick(1, continuous=False), "gap"), (["stop", "operator", "account"], "stopped")]:
        current.append(event(current, action))
        actual = [assess(engine, current, request) for request in DATA["requests"]]
        assert [d["limits"]["effect"] for d in actual] == WANT[key]
        assert all(not d["active"] for d in actual)
    with pytest.raises(Failure, match="withdrawn"):
        assess(engine, current + [event(current, tick(2))], ["expose", 1])


def test_repair_is_monotone_across_rollback_and_unrelated_holds(engine):
    current = active()
    for (cut, name, flag), expected in zip(GOV["ticks"], EXPECT["after_ticks"], strict=True):
        current.append(event(current, tick(cut, **{name: flag})))
        report = assess(engine, current, ["expose", 1])
        assert not report["active"] and report["reason"] == expected
    for field, flag in product(GOV["coordinates"], (True, False)):
        path = active()
        for action in (tick(1, changes=[field]), tick(2, continuous=flag), tick(3)):
            path.append(event(path, action))
        assert assess(engine, path, ["expose", 1])["reason"] == "reapproval_required"
        for stale in (tick(1), tick(3)):
            with pytest.raises(Failure, match=EXPECT["stale_cut"]):
                assess(engine, path + [event(path, stale)], ["inquire"])
        with pytest.raises(Failure, match="reapproval_required"):
            assess(engine, path + [event(path, ["recheck", "operator"])], ["inquire"])
        with pytest.raises(Failure, match="self_approval"):
            action = ["approve", PROPOSAL["author"], "desk", 7, DATA["expires"]]
            assess(engine, path + [event(path, action)], ["inquire"])


def test_owner_and_build_cannot_be_overridden_by_positive_signals(engine):
    path = active()
    path.append(event(path, tick(1)))
    for key, why in [
        ("owner", "authority_changed"), ("build", "artifact_mismatch"),
        ("read", "read_revoked"), ("review", "unsupported_capability"),
    ]:
        result = assess(engine, path, ["expose", 1], env=READY | {key: False})
        assert not result["active"] and result["reason"] == why
    malformed = deepcopy(path)
    malformed[-1]["action"][5] = 1
    with pytest.raises(Failure):
        assess(engine, malformed, ["reduce", "O8", 1])


def test_at_the_ordinary_bound_only_stop_and_its_delivery_fit(engine):
    log = active()
    n = GOV["max_events"] - len(log)
    for cut in range(1, n + 1):
        log.append(event(log, tick(cut)))
    assert assess(engine, log[:-1], ["expose", 1])["active"]
    at_bound = assess(engine, log, ["expose", 1])
    assert not at_bound["active"] and at_bound["reason"] == EXPECT["at_capacity"]
    assert read_trail(log, at_bound)["application"]["goal"] == "record"
    with pytest.raises(ValueError):
        read_trail(log, at_bound | dict(active=True, reason=None))
    assert assess(engine, log, ["reduce", "O8", 1])["limits"]["effect"] == "pass"
    for ordinary in (tick(n + 1), ["recheck", "operator"]):
        extra = log + [event(log, ordinary)]
        with pytest.raises(Failure, match=EXPECT["at_capacity"]):
            assess(engine, extra, ["inquire"])
        with pytest.raises(ValueError, match="buffer"):
            read_trail(extra, claimed_delivery(at_bound, ordinary))
    for action, phase in zip(GOV["drain"], EXPECT["drained"], strict=True):
        log.append(event(log, action))
        result = assess(engine, log, ["inquire"])
        assert result["phase"] == phase and not result["active"]
        assert result["reason"] == "withdrawn" and result["limits"]["remaining"] == 2
        assert read_trail(log, result)["application"]["goal"] == "stop"
    assert not result["unacknowledged"]


def read_trail(history, decision):
    """An activated run keeps its empty slot even after the grant is withdrawn."""
    binding = dict(account=PROPOSAL["account"], policy="fixed", execution="paper", run="a", slot="A", assessment="cut")
    scope = binding | dict(
        author_role="author", approver="operator", approver_role="operator",
        maximum=decision["maximum"], expires=decision["expires"],
    )
    # A claimed activation before approval cannot allocate even an empty slot.
    assigned = decision["maximum"] is not None and any(event["action"][0] == "activate" for event in history)
    returned = decision["goal"] == "stop" and decision["phase"] == "reconciled"
    charge = decision["maximum"] if assigned else 0
    if assigned and returned:
        charge = 1
    return lifecycle(dict(
        proof=PROPOSAL["proof"], binding=binding, review_scope=scope, trace=dict(events=history),
        decision=decision | dict(candidate_hold=None), history=dict(missing=[], cut=0), evaluation="candidate",
        rows=[dict(used=0, reserved=1), dict(used=2, reserved=2), dict(used=2, reserved=0)],
        simulation=dict(orders=[], new_fills=0), first_difference=None, support=dict(finding=None),
        account=dict(
            members=[dict(run="a", slot="A")] if assigned else [], opening=[["A", 1, 400]] if assigned else [],
            links=[], ledger=dict(outstanding={}),
            allocation=dict(by_slot=dict(A=charge) if assigned else {}, charged=charge, available=12 - charge),
        ),
        posted=[],
    ))


def claimed_delivery(prior, action):
    """Also move the final summary so revision or phase alone cannot reveal a rejected step."""
    d = prior | dict(revision=prior["revision"] + 1)
    match action:
        case ["approve", actor, _, cap, expiry]:
            d.update(phase="approved", reviewer=actor, maximum=cap, expires=expiry, target_version=None, goal=None)
        case ["activate" | "recheck", _]:
            d.update(phase="committed", target_version=d["revision"], goal="record")
        case ["apply"]:
            d.update(phase="propagated")
        case ["reconcile"]:
            d.update(phase="reconciled")
        case ["tick", *_]:
            pass
        case _:
            raise AssertionError(action)
    d["unacknowledged"] = d["phase"] in ("committed", "propagated")
    return d


def test_approval_must_cover_the_peak_before_any_recording(engine):
    # The interior row needs 1 opening lot + 2 used + 2 reserved.
    unapproved = engine("campaignGate", proposal=PROPOSAL, history=[], env=READY)
    for cap in range(14):
        grant = active()[0]
        grant["action"][3] = cap
        claim = claimed_delivery(unapproved, grant["action"])
        if 5 <= cap <= 12:
            actual = engine("campaignGate", proposal=PROPOSAL, history=[grant], env=READY)
            assert read_trail([grant], actual) == read_trail([grant], claim)
        else:
            with pytest.raises(Failure, match="outside_approval"):
                engine("campaignGate", proposal=PROPOSAL, history=[grant], env=READY)
            with pytest.raises(ValueError, match="approval limit"):
                read_trail([grant], claim)


def test_review_history_agrees_with_world_at_every_recording_phase(engine):
    signals = [
        {}, dict(continuous=False), dict(qualified=False), dict(ledger=False),
        dict(authority=False), dict(changes=["policy"]),
    ]
    actions = [row["action"] for row in active()] + [
        ["recheck", "operator"], ["stop", "operator", "account"], tick(6),
    ]
    outcomes = Counter()
    events = 0

    def decide(history):
        return engine("campaignGate", proposal=PROPOSAL, history=history, env=READY)

    for length, a, b, restored in product(range(5), signals, signals, (False, True)):
        prefix = active()[:length]
        for cut, signal in enumerate([a, b] + ([{}] if restored else []), 1):
            prefix.append(event(prefix, tick(cut, **signal)))
        prior = decide(prefix)
        assert read_trail(prefix, prior)["result"] == "cut"
        # A hold matters at the last observation too, even without a later delivery.
        if prior["reason"] not in (None, "missing_approval"):
            for stale in (dict(active=True), dict(reason=None)):
                with pytest.raises(ValueError):
                    read_trail(prefix, prior | stale)
        for action in actions:
            history = prefix + [event(prefix, action)]
            events += len(history)
            try:
                decision = decide(history)
            except Failure as refusal:
                assert refusal.code in {
                    "missing_approval", "pending_input", "gap", "unqualified", "unreconciled", "revoked",
                    "scope_changed", "request_conflict", "reapproval_required", "recheck_required",
                }
                outcomes[refusal.code] += 1
                with pytest.raises(ValueError):
                    read_trail(history, claimed_delivery(prior, action))
            else:
                assert read_trail(history, decision)["result"] == "cut"
                outcomes["readable"] += 1
    assert outcomes.total() == 5 * 6 * 6 * 2 * 7
    assert {"revoked", "reapproval_required", "recheck_required", "readable"} <= outcomes.keys()
    print(dict(accepted=outcomes["readable"], refused=outcomes.total() - outcomes["readable"], events=events))
