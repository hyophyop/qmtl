"""Only applied, posted quotes may mark the common recording account."""

from pathlib import Path
import json
import time

import pytest

from qmtl_runtime.deployment import Deployment
from scripts.campaign_cases import query, review, submission, validate
from scripts.strategy_cases import quote

CASE = json.loads(Path("contracts/fixtures/campaign_consistency.json").read_bytes())
SAMPLE, WANT = CASE["input"], CASE["expected"]


def activate(owner, account, slot, final_bid, *, conflict=None):
    call = owner.client().call
    key = account + slot
    request = submission(key, slot)
    request["dag"]["account"] = account
    quotes = [e for e in request["dag"]["recording"]["events"] if e["type"] == "quote"]
    assert quotes[-1]["seq"] == SAMPLE["end"][0]
    quotes[-1].update(bid=final_bid, ask=final_bid + 5)
    if conflict == "session":
        for event in quotes:
            event["session"] = "different"
    elif conflict == "source_time":
        quotes[-1]["at"][0] -= 1
    elif conflict:
        quotes[-1][conflict] += 1
    result = call(request)
    assert validate(result)["state"] == "candidate"
    command = review(
        result,
        "approve",
        key + "ok",
        account=account,
        maximum=2,
        expires=time.time_ns() + 300_000_000_000,
    )
    owner.operate("world", command)
    owner.operate("world", review(call(query(result)), "activate", key + "go"))
    return result


def finish(owner, name, order, bid, stop):
    call = owner.client().call
    account = name + order
    runs = {slot: activate(owner, account, slot, bid) for slot in SAMPLE["slots"]}
    assert len({r["progress"]["binding"]["input"] for r in runs.values()}) == 1
    for slot in order:
        partial = stop and slot == SAMPLE["stop_after"][0]
        owner.operate("dag", dict(op="hold_stage", stage="first_record" if partial else None))
        current = call(query(runs[slot], "resume"))
        if partial:
            assert validate(current)["orders"][0][0] == SAMPLE["stop_after"][1]
            owner.operate("world", review(current, "stop", account + "stop", scope="strategy"))
            owner.operate("dag", dict(op="hold_stage", stage=None))
            current = call(query(runs[slot], "resume"))
            assert current["progress"]["state"] == "withdrawn"
            if slot == order[0]:
                # A has been activated, but has not posted its later price.
                opening = current["progress"]["account"]
                assert opening["ledger"]["valuation"] == SAMPLE["opening"][2] * 100
        assert current["progress"]["complete"]
    if stop:
        slot, notice = SAMPLE["notice"]
        stopped = call(query(runs[slot]))
        assert stopped["progress"]["account"]["summary"][:6] == WANT["before_late_fill"]
        command = review(stopped, "notice", account + "late", notice=notice)
        receipt = owner.operate("world", command)
        assert receipt["notice_applied"] and receipt == owner.operate("world", command)
    final = validate(call(query(runs["A"], "trace")))["account"]
    assert final == validate(call(query(runs["B"])))["account"]
    assert final["summary"] == WANT["balance"] + WANT["net_nav"][name]
    assert final["valuation_source"] == WANT["position"]
    ledger = final["ledger"]
    assert ledger["valuation"] == bid * 100 and ledger["reconciled"]
    assert {row[-1] for row in ledger["by_owner"].values()} == {WANT["slot_net"][name]}
    assert [item["slot"] for item in final["links"] if item["action"] == "new"] == list(order)
    assert sum(link["late"] for link in final["links"]) == int(stop)
    return runs, final


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_account_uses_the_latest_posted_source_position_after_a_stop(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        for name, bid, stop in SAMPLE["cases"]:
            for order in SAMPLE["orders"]:
                runs, final = finish(owner, name, order, bid, stop)
        owner.stop("world", crash=True)
        owner.start("world")
        assert validate(owner.client().call(query(runs["B"])))["account"] == final


def test_no_valuation_for_incompatible_quotes_but_stops_and_obligations_survive(
    tmp_path, kernel_path
):
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        call = owner.client().call
        for conflict, reason in zip(SAMPLE["incompatible"], WANT["incompatible"], strict=True):
            a = activate(owner, conflict, "A", 5)
            b = activate(owner, conflict, "B", 5, conflict=conflict)
            call(query(a, "resume"))
            latest = call(query(b, "resume"))
            result = validate(latest)["account"]
            assert result["summary"] == WANT["balance"] + WANT["held"]
            assert result["valuation_source"] == {"reason": reason}
            assert "nav" not in result["ledger"] and "world" not in result["ledger"]
            # All obligations have settled, but complete reconciliation also requires a price.
            assert not result["ledger"]["outstanding"] and not result["ledger"]["reconciled"]
            stop = owner.operate(
                "world", review(latest, "stop", conflict + "stop", scope="account")
            )
            assert stop["balances"][conflict]["summary"] == result["summary"]
            assert not validate(call(query(a)))["allowed"]


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_diagnostics_separate_arrival_and_application(tmp_path, kernel_path, mode):
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        call = owner.client().call
        for i, seqs in enumerate(SAMPLE["arrivals"]):
            name = "probe" + str(i)
            request = submission(name, name)
            request["dag"]["recording"]["events"] = [
                {**quote("X", n, 0, 4, 9), "at": [0, 0, 10 * j]} for j, n in enumerate(seqs)
            ]
            request["dag"]["load"]["burst"] = len(seqs)
            result = call(request)
            progress = validate(call(query(result, "trace")))
            assert progress["state"] == "candidate"
            assert progress["support"]["scope"]["observed"]["positions"] == WANT["received"][i]
            assert progress["simulation"]["quotes"] == WANT["observations"]
            assert progress["applied_positions"] == WANT["applied"]
            assert progress["reuse"]["snapshot"]["position"] == WANT["applied"][0][1]
            assert all(not c["selected"] for c in progress["reuse"]["comparisons"])
