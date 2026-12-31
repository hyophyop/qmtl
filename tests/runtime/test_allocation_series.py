"""Two-step world decisions over the same recorded obligations."""

from copy import deepcopy
import sqlite3

import pytest

from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import case

DATA, WANT = case("allocation_series")
PLAN = DATA["plan"]
BASIS = PLAN["binding"]
ACCOUNT = BASIS["schema"]["account"]
CANCEL, TRADE, FINAL = (DATA[k] for k in ("cancel", "trade", "confirm"))


def cycle(key):
    ident, version, revision, target = DATA[key]
    common = dict(id=ident, target=target, allocation_version=version, account_version=revision)
    binding = deepcopy(BASIS)
    sample = deepcopy(DATA["sample"])
    if key == "second":
        change = DATA["next"]
        for name in ("cut", "source_revision"):
            binding[name] = change[name]
        for name in ("observed", "factor_limit"):
            sample[name] = change[name]
        for name in ("holding", "reserved"):
            sample["owners"][0][name] = change[name]
    return (
        common | dict(kind="plan", sample=binding | sample),
        common | dict(kind="approve", binding=binding, maximum=6),
        common | dict(kind="apply", binding=binding),
    )


P, APPROVE, APPLY = cycle("first")
Q, AUTHORIZE, INSTALL = cycle("second")
STEPS = [P, APPROVE, APPLY, CANCEL, TRADE, TRADE, FINAL, Q, AUTHORIZE, INSTALL, APPLY]


def run(engine, *events, plan=PLAN):
    return engine("allocationSeries", plan=plan, events=events)["frames"]


def test_two_approvals_keep_both_receipts_and_the_latest_account(engine):
    rows = run(engine, *STEPS)
    assert [row["account_version"] for row in rows] == WANT["versions"]
    assert [rows[i]["proposal"]["limits"] for i in (0, 7)] == WANT["allocations"]
    assert [rows[i]["receipt"] for i in (2, 9)] == WANT["receipts"]
    assert all(not row["trade"] for row in rows)
    assert all(rows[i]["receipt"] is None for i in (0, 1, 7, 8))
    assert rows[0]["summary"] == rows[1]["summary"] == [7, 6, 0, 4, 2, 0]
    assert rows[0]["proposal"]["reduce_first"] == ["A"]
    assert rows[4]["summary"] == rows[5]["summary"] == WANT["after_trade"]
    assert rows[5]["result"] == "duplicate"
    assert rows[6]["summary"] == WANT["after_cancel"]
    assert rows[-1]["summary"] == rows[-2]["summary"] == WANT["receipts"][1]["summary"]
    assert rows[-1]["receipt"] == WANT["receipts"][0]
    retries = run(engine, *STEPS, P, APPROVE, APPLY, INSTALL)[-4:]
    assert all(r["result"] == "retry" and r["account_version"] == 16 for r in retries)
    assert [r["receipt"]["id"] for r in retries[-2:]] == WANT["receipts_after_retry"]


def test_never_use_a_caller_supplied_limit_or_a_different_obligation(engine):
    for change, reason in [
        ({"target": 7}, "target_mismatch"),
        ({"allocation_version": 9}, "version_conflict"),
        ({"account_version": 12}, "version_conflict"),
        ({"sample": P["sample"] | {"observed": 94}}, "stale_input"),
    ]:
        with pytest.raises(Failure, match=reason):
            run(engine, P | change)
    for owner in (0, 1):
        for field in ("reserved", "holding"):
            altered = deepcopy(P)
            altered["sample"]["owners"][owner][field] += 1
            with pytest.raises(Failure, match="obligation_mismatch"):
                run(engine, altered)
    for events, reason in [
        ([APPROVE], "missing_plan"),
        ([P, APPLY], "missing_approval"),
        ([P, APPROVE | {"maximum": 2}], "outside_approval"),
        ([P, APPROVE, TRADE, APPLY], "version_conflict"),
        ([P, CANCEL, APPROVE], "version_conflict"),
        ([P, APPROVE, APPROVE | {"maximum": 7}], "request_conflict"),
        ([*STEPS, APPLY | {"target": 5}], "request_conflict"),
        ([*STEPS, P | {"sample": P["sample"] | {"liquid": 9000}}], "request_conflict"),
        ([P, P | {"id": "alternative", "sample": P["sample"] | {"liquid": 9000}}], "request_conflict"),
    ]:
        assert reason in WANT["holds"]
        with pytest.raises(Failure, match=reason):
            run(engine, *events)


def test_two_permitted_plans_cannot_spend_the_same_version_twice(engine):
    peer, other, apply = (item | {"id": "competing"} for item in (P, APPROVE, APPLY))
    first = [P, APPROVE, peer, other]
    for winner, loser in ((APPLY, apply), (apply, APPLY)):
        assert run(engine, *first, winner)[-1]["receipt"]["id"] == winner["id"]
        with pytest.raises(Failure, match="version_conflict"):
            run(engine, *first, winner, loser)
    newer = deepcopy(peer)
    newer["sample"].update(cut=101, observed=98, source_revision=9)
    with pytest.raises(Failure, match="stale_input"):
        run(engine, P, APPROVE, newer, APPLY)
    with pytest.raises(Failure, match="stale_input"):
        run(engine, newer, P)


@pytest.mark.parametrize("phase", ["plan", "approve", "apply"])
@pytest.mark.parametrize("field,other", [
    ("schema", 2), ("currency", "EUR"), ("scale", 1), ("round", "after_net"),
    ("rule", 2), ("lot", 5), ("market", "Y"), ("world", "other"), ("account", "elsewhere"),
])
def test_each_handshake_field_is_bound_at_all_three_cuts(engine, phase, field, other):
    attempt = deepcopy([P, APPROVE, APPLY])
    i = ["plan", "approve", "apply"].index(phase)
    attempt[i]["sample" if i == 0 else "binding"]["schema"][field] = other
    with pytest.raises(Failure, match="incompatible_schema|outside_approval"):
        run(engine, *attempt)


@pytest.mark.parametrize("field,other", [
    ("owners", ["B", "A"]), ("source_revision", 7), ("policy", 2), ("cut", 101),
])
def test_approval_cannot_change_the_basis_or_owner_order(engine, field, other):
    for prior, event in [([P], APPROVE), ([P, APPROVE], APPLY)]:
        changed = event | {"binding": BASIS | {field: other}}
        with pytest.raises(Failure, match="outside_approval"):
            run(engine, *prior, changed)


def test_signed_targets_are_not_netted_and_incomplete_inputs_are_refused(engine):
    alternative = deepcopy(P)
    alternative["sample"]["owners"][0].update(target=-4, holding=4, reserved=0)
    alternative["sample"]["owners"][1].update(target=0)
    with pytest.raises(Failure, match="obligation_mismatch"):
        run(engine, alternative)
    sale = deepcopy(Q)
    sale["sample"]["owners"][0]["target"] = -1
    sale["target"] = 5
    row = run(engine, *STEPS[:7], sale)[-1]
    assert row["proposal"]["limits"] == {"A": -1, "B": 4}
    assert row["proposal"]["target"] == 5
    del sale["sample"]["owners"][1]["performance"]
    with pytest.raises(Failure, match="missing_input"):
        run(engine, *STEPS[:7], sale)


@pytest.mark.parametrize("damage", [
    "update subscription_runs set plan='[]'",
    "update subscription_runs set total=0",
    "update subscription_runs set proof='old'",
    "update subscription_log set request=x'00'",
    "update subscription_log set result='[]'",
    "update subscription_log set event='{}'",
    "update subscription_log set result=x'01'",
    "delete from subscription_log",
])
def test_an_invalid_record_or_foreign_writer_never_install_a_limit(engine, damage):
    from qmtl_runtime.portfolio import Portfolio

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        owner = Portfolio(db, engine)
        request = dict(op="portfolio", action="allocation", account=ACCOUNT, request="r1", plan=PLAN, event=P)
        with pytest.raises(Failure, match="forbidden"):
            owner.operate("client", request)
        with pytest.raises(Failure, match="wrong_scope"):
            owner.operate("operator", request | {"account": "other"})
        owner.operate("operator", request)
        db.execute(damage)
        with pytest.raises(Failure, match="invalid_checkpoint"):
            owner.operate("operator", dict(op="portfolio", action="allocation", account=ACCOUNT))
    finally:
        db.close()


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_restart_after_approval_and_retry_of_original_request(tmp_path, kernel_path, mode):
    from qmtl_runtime.deployment import Deployment

    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        def request(**extra):
            return owner.operate("world", dict(op="portfolio", action="allocation", account=ACCOUNT, **extra))

        def append(n, event):
            return request(request=f"e{n}", event=event, **({"plan": PLAN} if n == 0 else {}))

        for n, event in enumerate(STEPS[:-1]):
            result = append(n, event)
            if n == 2:
                original = result["frame"]
            if n in (1, 8):
                owner.stop("world", crash=True)
                owner.start("world")
                assert request() == result | {"cache": "replay"}
            if n == 4:
                with pytest.raises(Failure):
                    append(5, FINAL | {"cumulative": 0})
                assert request()["total"] == 5
        repeated = append(2, APPLY)
        assert repeated["original"] == original
        assert repeated["frame"] == result["frame"]
        assert repeated["frame"]["receipt"] == WANT["receipts"][1]
        with pytest.raises(Failure, match="request_conflict"):
            append(2, INSTALL)
        again = append(10, APPLY)
        assert again["frame"]["receipt"] == WANT["receipts"][0]
        assert again["frame"]["summary"] == result["frame"]["summary"]
        assert request(evict=True) == again | {"cache": "replay"}


def test_verify_saved_prefix_before_skipping_the_repeat_exchange(engine):
    from qmtl_runtime.portfolio import Portfolio

    exchanges = []

    def replay(*args, **kwargs):
        result = engine.exchange(*args, **kwargs)
        exchanges.append(result.request_bytes + result.response_bytes)
        return result.value

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        owner = Portfolio(db, replay)
        base = dict(op="portfolio", action="allocation", account=ACCOUNT)

        def send(index):
            return owner.operate("operator", base | dict(plan=PLAN, request=f"r{index}", event=STEPS[index]))

        saved = [send(n)["frame"] for n in range(len(STEPS))]
        exchanges.clear()
        retry = send(2)
        assert exchanges == []
        assert retry["frame"] == saved[-1] and retry["original"] == saved[2]
        assert owner.operate("operator", base | dict(evict=True))["frame"] == saved[-1]
        assert len(exchanges) == 1 and exchanges[0] > 0
        assert send(2) == retry and len(exchanges) == 1
        db.execute("update subscription_log set event=x'01' where pos=1")
        with pytest.raises(Failure, match="invalid_checkpoint"):
            send(2)
        assert len(exchanges) == 1
    finally:
        db.close()
