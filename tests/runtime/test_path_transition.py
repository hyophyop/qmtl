"""Exercise both sides of the preparation wait, including abort and recovery headroom."""

import json
from dataclasses import replace
from ipaddress import ip_address

import pytest
from qmtl_runtime.market_stream import Route
from qmtl_runtime.path_address import Endpoint, Resolution, Role, Score, candidate
from qmtl_runtime.path_policy import Capacity, Observed
from qmtl_runtime.path_search import Method, select
from qmtl_runtime.path_transition import (
    Committed,
    Hold,
    Overlap,
    Subscription,
    abort,
    close,
    handle,
    prepare,
    shrink,
    switch,
)
from qmtl_runtime.transport import Failure

from scripts.path_study import COSTS, CUT, FIXTURE, owner, prefix

DATA = json.loads(FIXTURE.read_text())["input"]
ALL = prefix(DATA)
PICK = select(ALL, 6, frozenset({8}), Method.CONTRIBUTION)
CURRENT = prefix(DATA, PICK.chosen)
INITIAL = owner(DATA, CURRENT)
OLD = Route(5, 1)
NEW = Route(7, 1)


def begin(state=INITIAL, add=NEW):
    result = prepare(state, CURRENT, OLD, add, COSTS)
    assert isinstance(result, Overlap)
    return result


def usage(state):
    return {q.scope: q.used for q in state.limits}


def test_recover_the_new_target_before_one_of_the_obsolete_sockets_closes():
    prior = owner(DATA, ALL)
    changed = shrink(prior, PICK)
    assert isinstance(changed, Committed)
    state = changed.owner
    assert state.target.paths == PICK.chosen and state.target.plan == prior.target.plan + 1
    assert state.pool.active == state.ready == state.target.members
    assert state.pool.closing == changed.retiring == frozenset({"p6g1", "p7g1"})
    assert usage(state) == usage(prior) and state.pool.occupied == 8
    assert shrink(state, PICK) == Hold("stale_plan")
    one = close(state, "p6g1")
    assert close(one, "p6g1") is one and usage(one)["slots"] == 7
    two = close(one, "p7g1")
    assert usage(two)["slots"] == 6 and not two.pool.closing
    assert two.target == state.target


def test_the_replacement_has_one_debit_and_requires_its_own_current_first_input():
    receipt = begin()
    ready = replace(receipt.opening, now_us=CUT + 10)
    assert usage(ready) == dict(slots=7, attempts=1, control=1)
    assert switch(receipt, ready, None) == Hold("waiting_subscription")
    assert switch(receipt, ready, Subscription(NEW, CUT + 1, None)) == Hold("waiting_input")
    for proof in (
        Subscription(OLD, CUT, CUT),
        Subscription(NEW, CUT - 1, CUT),
        Subscription(NEW, CUT, CUT + 11),
        Subscription(Route(7, 2), CUT, CUT),
    ):
        assert switch(receipt, ready, proof) == Hold("invalid_subscription")
    proof = Subscription(NEW, CUT + 1, CUT + 2)
    result = switch(receipt, ready, proof)
    assert isinstance(result, Committed)
    state = result.owner
    assert usage(state) == usage(ready) and len(state.ready) == len(CURRENT.paths)
    assert state.pool.closing == {handle(OLD)} and handle(NEW) in state.ready
    assert handle(OLD) not in state.ready and not state.pool.opening
    assert switch(receipt, state, proof) == Hold("stale_plan") and abort(receipt, state) is state
    assert usage(close(state, handle(OLD))) == dict(slots=6, attempts=1, control=1)


@pytest.mark.parametrize(
    "change",
    [
        "plan",
        "generation",
        "clock",
        "age",
        "slots",
        "attempts",
        "control",
        "ready",
        "recovery",
        "dwell",
        "fixed",
        "lost_charge",
        "incomplete",
    ],
)
def test_stale_or_starved_after_prepare_always_keeps_the_original(change):
    receipt = begin()
    current = receipt.opening
    edits = {}
    if change == "plan":
        edits["target"] = replace(current.target, plan=2)
    if change == "generation":
        edits["target"] = replace(current.target, paths=(Route(1, 2), *CURRENT.paths[1:]))
    if change == "clock":
        edits["now_us"] = CUT - 1
    if change == "age":
        edits["now_us"] = CUT + 11
    if change in {"slots", "attempts", "control"}:
        edits["limits"] = tuple(
            replace(q, limit=q.limit - 1) if q.scope == change else q for q in current.limits
        )
    if change == "ready":
        edits["ready"] = current.ready - {handle(OLD)}
    if change == "recovery":
        edits["recovered"] = False
    if change == "dwell":
        edits["target"] = replace(current.target, minimum_stay_us=CUT + 1)
    if change == "fixed":
        edits["target"] = replace(current.target, exploratory=False)
    if change == "lost_charge":
        edits["limits"] = tuple(
            replace(q, used=0) if q.scope == "attempts" else q for q in current.limits
        )
    if change == "incomplete":
        edits["limits"] = current.limits[:-1]
    state = replace(current, **edits)
    assert isinstance(switch(receipt, state, Subscription(NEW, CUT, CUT)), Hold)
    assert handle(OLD) in state.pool.active and handle(NEW) not in state.pool.active


def test_abort_keeps_debits_and_a_late_abort_cannot_hit_a_second_preparation():
    # Enough preallocated capacity for a second admission after acknowledged close.
    initial = replace(INITIAL, limits=tuple(replace(q, limit=q.limit + 1) for q in INITIAL.limits))
    receipt = begin(initial)
    abandoned = abort(receipt, receipt.opening)
    assert abandoned.target == INITIAL.target and abandoned.pool.closing == {handle(NEW)}
    assert usage(abandoned) == usage(receipt.opening)
    freed = close(abandoned, handle(NEW))
    assert usage(freed) == dict(slots=6, attempts=1, control=1)
    assert prepare(freed, CURRENT, OLD, NEW, COSTS) == Hold("retired")
    next_attempt = begin(freed, Route(7, 2))
    assert abort(receipt, next_attempt.opening) is next_attempt.opening
    assert isinstance(switch(receipt, next_attempt.opening, Subscription(NEW, CUT, CUT)), Hold)


def test_nonoptional_recovery_and_fixed_counts_take_precedence():
    fixed = replace(INITIAL, target=replace(INITIAL.target, exploratory=False))
    pending = replace(INITIAL, recovered=False)
    for state in (fixed, pending):
        assert isinstance(prepare(state, CURRENT, OLD, NEW, COSTS), Hold)
    assert prepare(INITIAL, CURRENT, Route(8, 1), NEW, COSTS) == Hold("required")
    assert prepare(INITIAL, CURRENT, OLD, Route(3, 2), COSTS) == Hold("already_member")
    assert prepare(INITIAL, CURRENT, OLD, OLD, COSTS) == Hold("retired")
    assert prepare(INITIAL, CURRENT, OLD, NEW, COSTS[:-1]) == Hold("incomplete_budget")
    assert prepare(INITIAL, CURRENT, OLD, NEW, COSTS + (("account", 2),)) == Hold(
        "incomplete_budget"
    )
    protected = replace(INITIAL, limits=INITIAL.limits + (Capacity("account", 2, 0, 1),))
    assert prepare(protected, CURRENT, OLD, NEW, COSTS + (("account", 2),)) == Hold("account")
    all_owner = owner(DATA, ALL)
    for width in (1, 2, 8):
        assert shrink(all_owner, select(ALL, width, frozenset({8}), Method.FIXED)) == Hold(
            "target_size"
        )
    assert shrink(all_owner, select(ALL, 6, frozenset(), Method.CONTRIBUTION)) == Hold("required")
    assert shrink(
        replace(all_owner, target=replace(all_owner.target, exploratory=False)), PICK
    ) == Hold("fixed_target")


def test_reconnect_identity_requires_current_dns_and_role_specific_verified_evidence():
    host = Endpoint("feed.example", Role.MARKET)
    ip = ip_address("2001:db8::2")
    addresses = Resolution(host, frozenset({ip}), 10, 20)
    score = Score(host, ip, host.hostname, Observed(1, 2, 10, 8), 1, -50)
    allowance = Capacity("attempts", 2, 0, 1)

    def choose(item=score, *, at=18, reconnect=True):
        return candidate(
            host, addresses, item, allowance, plan=1, generation=2, now_us=at, reconnect=reconnect
        )

    assert choose()
    assert not choose(at=9) and not choose(at=19) and not choose(at=20)
    assert not choose(reconnect=False)
    for update in (
        dict(address=ip_address("2001:db8::1")),
        dict(verified_name="wrong.example"),
        dict(endpoint=replace(host, role=Role.ORDER)),
        dict(first_valid_savings_us=0, setup_savings_us=99),
        dict(evidence=Observed(1, 3, 10, 10)),
    ):
        assert not choose(replace(score, **update))
    for invalid in ("192.0.2.1", "http://x.example", "bad domain", "x.example/secret"):
        with pytest.raises(Failure):
            replace(host, hostname=invalid)


def test_acknowledged_closures_during_prepare_restore_only_the_released_slots():
    pool = replace(INITIAL.pool, closing=frozenset({"p6g1", "p6g2"}))
    limits = tuple(
        replace(q, used=q.used + 3, limit=q.limit + 3) if q.scope == "slots" else q
        for q in INITIAL.limits
    )
    receipt = begin(replace(INITIAL, pool=pool, limits=limits))
    current = receipt.opening
    proof = Subscription(NEW, CUT, CUT)
    for name in ("p6g1", "p6g2"):
        current = close(current, name)
        assert close(current, name) is current
        committed = switch(receipt, current, proof)
        assert isinstance(committed, Committed)
        assert usage(committed.owner) == usage(current)
        assert usage(current)["slots"] == current.pool.occupied + 1
        for scope in ("slots", "attempts", "control"):
            missing = tuple(
                replace(q, used=q.used - 1) if q.scope == scope else q for q in current.limits
            )
            assert switch(receipt, replace(current, limits=missing), proof) == Hold("lost_charge")


def test_abort_during_recovery_retires_only_the_original_opening():
    receipt = begin()
    current = receipt.opening
    recovered = Route(1, 2)
    membership = (recovered, *current.target.paths[1:])
    target = replace(current.target, paths=membership)
    pool = replace(current.pool, active=target.members)
    changed = replace(current, target=target, pool=pool, ready=target.members)
    assert switch(receipt, changed, Subscription(NEW, CUT, CUT)) == Hold("stale_plan")
    stopped = abort(receipt, changed)
    assert stopped.target == target and stopped.ready == target.members
    assert not stopped.pool.opening and stopped.pool.closing == {handle(NEW)}
    assert usage(stopped) == usage(current)
    assert abort(receipt, stopped) is stopped
    released = close(stopped, handle(NEW))
    assert usage(released) == dict(slots=6, attempts=1, control=1)
    assert recovered in released.issued and NEW in released.issued
