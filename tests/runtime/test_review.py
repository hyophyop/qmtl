"""Institutional evidence and action validation at the pure boundary."""

import pytest
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from scripts.campaign_cases import DATA, WANT, sample


@pytest.fixture
def native(kernel_path):
    with Kernel(kernel_path) as kernel:
        yield kernel


def test_supplementation_and_trade_eligibility(native):
    load = sample()
    warm = native("campaignPrepare", **load)
    assert warm["supplemented"] == [[DATA["backfill_ms"], 1]]
    assert not warm["missing"] and len(warm["history"]) == DATA["warmup"]
    valid = native("campaignAssess", **load)
    assert valid["outcome"] == WANT["findings"][0]
    sim = valid["simulation"]
    assert not valid["first_difference"]
    orders = [r["command"] for r in sim["rows"] if r["command"]]
    postings = sim.pop("postings")
    fills = [p for p in postings if p[1] == "fill"]
    assert fills == [[2, "fill", "F8", "O8", 1]]
    assert len([p for p in postings if p[1] == "new"]) == 1
    sim.pop("rows")
    assert sim.pop("peak") == 2
    assert {**sim, "orders": orders, "new_fills": len(fills)} == WANT["simulation"]
    past = native("campaignAssess", **sample(past=True))
    assert past["simulation"]["quotes"] == 2 and past["outcome"] == "candidate"
    incident = sample(incident=True)
    delayed = native("campaignAssess", **incident)
    assert delayed["outcome"] == "candidate"
    rows = delayed["simulation"]["rows"]
    assert [r["event"]["id"] for r in rows if r["automatic"]] == [59]
    assert rows[-2]["event"]["at"] == [950, 950, 1001]
    # Moving the receive stamp too would make the explicit timer early.
    incident["recording"]["events"][-2]["at"][1] = 1001
    with pytest.raises(Failure, match="early_timer"):
        native("campaignAssess", **incident)


def test_history_and_failed_evaluation_refuse_incomplete_evidence(native):
    load = sample()
    partial = native("campaignAssess", **{**load, "backfill": []})
    assert partial["outcome"] == "missing_history" and partial["missing"] == [DATA["backfill_ms"]]
    assert partial["simulation"] is None
    candle = load["backfill"][0]
    provisional = native("campaignPrepare", **{**load, "backfill": [{**candle, "final": False}]})
    assert provisional["missing"] == partial["missing"]
    for extra, expected in [
        ([candle, {**candle, "hlc": [16, 3, 15]}], "conflict"),
        ([{**candle, "at": [DATA["backfill_ms"], 0, 1]}], "noncausal_input"),
    ]:
        with pytest.raises(Failure, match=expected):
            native("campaignAssess", **{**load, "backfill": extra})
    events = load["recording"]["events"]
    load["recording"]["events"] = events[:1]
    failed = native("campaignAssess", **load)
    assert failed["outcome"] == "evaluation_failed" and failed["simulation"]["quotes"] == 1
    load["recording"]["events"] = events[:1] * (DATA["max_observations"] + 1)
    with pytest.raises(Failure, match="buffer_limit"):
        native("campaignAssess", **load)
    load["recording"]["events"] = events[:3] + events[4:]
    with pytest.raises(Failure, match="gap"):
        native("campaignAssess", **load)


def test_committed_rights_are_rechecked_after_delivery(native):
    author, operator, account = DATA["author"], DATA["reviewer"], DATA["account"]
    proposal = dict(author=author, account=account, demand=2, ceiling=12, hold=None, proof="digest")
    env = dict(now=1, owner=True, build=True, read=True, generation="t1")
    events = []

    def read(history=None, current=None):
        return native(
            "campaignGate",
            proposal=proposal,
            history=events if history is None else history,
            env=current or env,
        )

    def record(action, at=env):
        return dict(revision=len(events) + 1, env=at, action=action, proof=proposal["proof"])

    for event, why in [
        (["approve", author, account, 3, 100], "self_approval"),
        (["activate", operator], "missing_approval"),
        (["approve", operator, "outside", 3, 100], "outside_approval"),
        (["approve", operator, account, 1, 100], "outside_approval"),
        (["approve", operator, account, 13, 100], "outside_approval"),
        (["approve", operator, account, 2, 1], "expired"),
    ]:
        with pytest.raises(Failure, match=why):
            read([record(event)])
    states = [read()]
    for command in [
        ["approve", operator, account, 2, 100],
        ["activate", operator],
        ["apply"],
        ["reconcile"],
    ]:
        events.append(record(command))
        states.append(read())
    for changed, reason in [
        ({"now": 100}, "expired"),
        ({"generation": "t2"}, "recheck_required"),
        ({"read": False}, "read_revoked"),
        ({"owner": False}, "authority_changed"),
        ({"build": False}, "artifact_mismatch"),
    ]:
        result = read(current={**env, **changed})
        assert not result["active"] and result["reason"] == reason
    restarted = {**env, "generation": "t2", "now": 20}
    check = [*events, record(["recheck", operator], restarted)]
    assert read(check, restarted)["phase"] == "committed" and not read(check, restarted)["active"]
    for command in [["stop", operator, "strategy"], ["apply"], ["reconcile"]]:
        events.append(record(command))
        states.append(read())
    assert [s["active"] for s in states] == WANT["active"]
    assert [s["phase"] for s in states] == WANT["phases"]
    assert all(not s["trade"] for s in states)
    assert states[-1]["reason"] == "withdrawn"
    with pytest.raises(Failure, match="withdrawn"):
        read(events + [record(["recheck", operator])])
    with pytest.raises(Failure, match="version_conflict"):
        read(events + [events[-1]])
    with pytest.raises(Failure, match="different_lineage"):
        read([{**events[0], "proof": "other"}])


def test_public_calculation_is_versioned_even_for_identical_declarations(native):
    a = dict(
        slot="A",
        graph="g",
        artifact="a",
        world="paper",
        domain="paper",
        as_of=1050,
        feed="recorded",
        market="X",
        position=60,
        input="d",
        read=True,
        revision=1,
        order=23,
    )

    def check(private=False, **changes):
        return native(
            "campaignShare", producer=a, reader={**a, "slot": "B", **changes}, private=private
        )

    variants = [{}, {"read": False}, {"position": 59}, {"order": 22}, {"artifact": "b"}]
    readers = [{**a, "slot": "B", **changes} for changes in variants]
    assert native("campaignCompare", producer=a, readers=readers) == [
        {"calculation": check(**change), "strategy_state": check(private=True, **change)}
        for change in variants
    ]
    with pytest.raises(Failure, match="buffer_limit"):
        native("campaignCompare", producer=a, readers=readers[:1]*33)
    assert check()["eligible"]
    assert check(private=True)["reason"] == "private_state"
    assert check(read=False)["reason"] == "read_revoked"
    for key, value in [
        ("as_of", 50),
        ("order", 22),
        ("position", 59),
        ("domain", "replay"),
        ("graph", "g2"),
        ("revision", 2),
        ("input", "e"),
        ("artifact", "b"),
    ]:
        assert check(**{key: value}) == dict(
            identical=False, eligible=False, reason="different_lineage"
        )
