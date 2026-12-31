"""Scoped operator evidence drives the real World owner, including recovery."""

from copy import deepcopy
from itertools import count
import time

import pytest

from examples.python.review_form import instruction
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.transport import Failure
from scripts.campaign_cases import query, review, submission
from scripts.dispatch_cases import case

DATA, WANT = case("campaign_governance")
GOOD = dict(continuous=True, qualified=True, ledger=True, authority=True)


def observe(run, cut, **changes):
    options = dict(cut=cut, scope=run["progress"]["review_scope"], **GOOD) | changes
    return instruction(run, f"tick{cut}", "tick", options)


def limits(result, attempt):
    return dict(
        op="review", action="limits", run=result["receipt"]["run"],
        revision=result["progress"]["decision"]["revision"], proof=result["progress"]["proof"],
        at_ns=time.time_ns(), attempt=attempt,
    )


class Desk:
    def __init__(self, owner):
        self.owner = owner
        self.call = owner.client().call
        self.ids = count()
        self.initial = self.call(submission("desk_test"))

    def lookup(self, *, resume=False):
        request = query(self.initial, "resume" if resume else "lookup")
        result = self.call(request)
        assert result["receipt"] == self.initial["receipt"]
        return result

    def send(self, request):
        return self.owner.operate("world", request)

    def operate(self, run, action, **options):
        event = review(run, action, f"event{next(self.ids)}", **options)
        reply = self.send(event)
        assert reply == self.send(event)
        assert not reply["trade"]
        return self.lookup()

    def approve(self, run):
        return self.operate(
            run, "approve", account=DATA["account"], maximum=DATA["maximum"],
            expires=time.time_ns()+300_000_000_000,
        )

    def pause(self, stage):
        self.owner.operate("dag", dict(op="hold_stage", stage=stage))

    def start(self):
        committed = self.operate(self.approve(self.initial), "activate")
        self.pause("propagated")
        propagated = self.lookup(resume=True)
        self.pause("reconciled")
        reconciled = self.lookup(resume=True)
        self.pause("first_record")
        partial = self.lookup(resume=True)
        self.stages = [s["progress"]["state"] for s in (committed, propagated, reconciled, partial)]
        assert self.stages == WANT["rollback"][:4]
        assert partial["grant"]["action"] == "campaign"
        assert partial["progress"]["allowed"]
        assert partial["progress"]["account"]["summary"][:3] == [1, 0, 1]
        saved = self.lookup()
        assert saved == {**partial, "grant": {**partial["grant"], "action": "lookup"}}
        return saved

    def inspect(self, run, attempt):
        report = self.send(limits(run, attempt))
        assert report["scope"] == ["paper", run["receipt"]["run"], DATA["account"], "X"]
        assert not report["trade"] and report["attempt"] == attempt
        return report


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_fresh_replay_scope_rollback_and_late_obligations(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        d = Desk(owner)
        active = d.start()
        scope = active["progress"]["review_scope"]
        assert set(scope) == set(DATA["coordinates"])
        assert scope["author"] != scope["approver"] and scope["maximum"] == DATA["maximum"]
        assert d.inspect(active, ["expose", 1])["effect"] == "outside_approval"
        assert d.inspect(active, ["reduce", "O8", 1])["effect"] == "pass"
        assert d.inspect(active, ["reduce", "O9", 1])["effect"] == "invalid_order"
        assert d.lookup() == active
        gap = observe(active, 1, continuous=False)
        with pytest.raises(Failure, match="unauthorized"):
            d.call(gap)
        saved = d.send(gap)
        assert saved == d.send(gap)
        with pytest.raises(Failure, match=WANT["conflict"]):
            d.send(gap | {"continuous": True})
        held = d.lookup(resume=True)
        assert held["progress"]["state"] == "gap" and not held["progress"]["verified"]
        assert d.inspect(held, ["expose", 1])["effect"] == "gap"
        assert d.inspect(held, ["reduce", "O8", 1])["effect"] == "pass"
        with pytest.raises(Failure, match="version_conflict"):
            d.send(limits(active, ["inquire"]))
        with pytest.raises(Failure, match=WANT["stale_cut"]):
            d.send(observe(held, 1) | {"id": "older"})
        d.send(observe(held, 2))
        ready = d.lookup()
        assert ready["progress"]["state"] == WANT["restored_input"]
        with pytest.raises(Failure, match="recheck_required"):
            d.operate(ready, "recheck")
        verified = d.lookup(resume=True)
        assert verified["progress"]["verified"] and not verified["progress"]["allowed"]
        d.operate(verified, "recheck")
        live = d.lookup(resume=True)
        assert live["progress"]["allowed"] and live["progress"]["orders"] == active["progress"]["orders"]
        assert live["progress"]["review_scope"]["expires"] == scope["expires"]
        d.send(observe(live, 3, scope=scope | {"policy": "institutional@2"}))
        changed = d.lookup()
        assert changed["progress"]["state"] == WANT["scope_changes"]
        assert changed["progress"]["trace"]["events"][-1]["action"][4] == ["policy"]
        with pytest.raises(Failure, match="scope_changed"):
            d.approve(changed)
        d.send(observe(changed, 4))
        owner.stop("world", crash=True)
        owner.start("world")
        assert d.send(gap) == saved
        restored = d.lookup()
        reverted = d.lookup(resume=True)
        assert reverted["progress"]["state"] == WANT["restored_scope"]
        assert not reverted["progress"]["allowed"]
        with pytest.raises(Failure, match="recheck_required|reapproval_required"):
            d.operate(reverted, "recheck")
        with pytest.raises(Failure, match="outside_approval"):
            d.operate(reverted, "approve", account="desk", maximum=3, expires=scope["expires"])
        approved = d.approve(reverted)
        assert not approved["progress"]["verified"]
        with pytest.raises(Failure, match="recheck_required"):
            d.operate(approved, "activate")
        repeated = d.lookup(resume=True)
        assert repeated["progress"]["verified"]
        committed = d.operate(repeated, "activate")
        d.pause("propagated")
        propagated = d.lookup(resume=True)
        d.pause("first_record")
        resumed = d.lookup(resume=True)
        later = (changed, restored, reverted, approved, repeated, committed, propagated, resumed)
        assert d.stages + [s["progress"]["state"] for s in later] == WANT["rollback"]
        assert resumed["progress"]["allowed"] and resumed["progress"]["orders"] == active["progress"]["orders"]
        assert d.send(gap) == saved
        stopped = d.operate(resumed, "stop", scope="world")
        assert d.inspect(stopped, ["expose", 1])["effect"] == "withdrawn"
        assert d.inspect(stopped, ["reduce", "O8", 1])["effect"] == "pass"
        assert d.inspect(stopped, ["reconcile"])["effect"] == "pass"
        with pytest.raises(Failure, match="withdrawn"):
            d.send(observe(stopped, 5))
        d.pause("propagated")
        applied = d.lookup(resume=True)
        d.pause(None)
        reconciled = d.lookup(resume=True)
        late = d.operate(reconciled, "notice", notice="F8")
        outcomes = []
        for result in [stopped, applied, reconciled, late]:
            entry, = result["progress"]["stops"]
            assert entry["handoff"] == scope["approver"] and entry["executor"]
            assert entry["pending"] == (entry["status"] != "acknowledged")
            assert bool(entry["applied_ns"]) == bool(entry["applied_by"])
            assert bool(entry["reconciled_ns"]) == (entry["status"] == "acknowledged")
            orders = entry["obligations"]["orders"]
            outcomes.append([entry["status"], sum(n for _, n, _ in orders)])
        assert outcomes == WANT["stop_status"]
        assert d.inspect(late, ["reduce", "O8", 1])["effect"] == "invalid_order"
        assert late["progress"]["orders"] == active["progress"]["orders"]
        assert d.lookup() == late


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_premature_approval_preserves_the_recorded_hold_and_revision(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        desk = Desk(owner)
        result = desk.approve(desk.initial)
        for (cut, field, _), why in zip(DATA["ticks"][::2], WANT["premature_approval"], strict=True):
            desk.send(observe(result, cut, **{field: False}))
            result = desk.lookup()
            assert result["progress"]["decision"]["reason"] == why
            with pytest.raises(Failure) as error:
                desk.approve(result)
            assert error.value.code == why
            if why == "revoked":
                assert "fresh healthy cut" in error.value.remedy and "new approval" in error.value.remedy
            assert desk.lookup() == result
        desk.send(observe(result, DATA["ticks"][-1][0]))
        restored = desk.lookup()
        assert restored["progress"]["decision"]["reason"] == WANT["restored_scope"]
        renewed = desk.approve(restored)
        assert renewed["progress"]["decision"]["phase"] == "approved"
        assert not renewed["progress"]["allowed"]


def test_incomplete_or_spoofed_observations_never_advance_a_revision(tmp_path, kernel_path):
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        d = Desk(owner)
        current = d.start()
        valid = observe(current, 1)
        for change in (dict(continuous=1), dict(ledger=None), dict(cut=0), dict(actor="operator")):
            with pytest.raises(Failure, match="invalid_input"):
                d.send(valid | change)
        for field in DATA["coordinates"]:
            scope = deepcopy(valid["scope"])
            del scope[field]
            with pytest.raises(Failure, match="invalid_input"):
                d.send(valid | {"scope": scope})
        with pytest.raises(Failure):
            d.send(limits(current, ["record"]))
        with pytest.raises(Failure, match="different_lineage"):
            d.send(limits(current, ["inquire"]) | {"proof": "other"})
        assert d.lookup() == current
        for n, (field, value) in enumerate(DATA["boundary"], 1):
            change = valid["scope"] | {field: value}
            d.send(observe(current, n, scope=change))
            current = d.lookup()
            assert current["progress"]["state"] == "scope_changed"
            assert current["progress"]["trace"]["events"][-1]["action"][4] == [field]
        assert not current["progress"]["allowed"]
        assert current["progress"]["account"]["summary"][:3] == [1, 0, 1]
