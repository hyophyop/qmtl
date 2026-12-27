"""Check each first consumer and exercise the operator boundary through real services."""

import time

import pytest
from qmtl import (
    Campaign,
    Cross,
    Failure,
    Load,
    Quotes,
    Recording,
    Session,
    Target,
    campaign,
    simulate,
    worker,
)
from qmtl_runtime.catalog import example
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.owner import profile
from qmtl_runtime.review_capabilities import ReviewCapabilities
from qmtl_runtime.transport import encode

from examples.python.operations import handler, two
from scripts.campaign_cases import review
from scripts.market_cases import DATA, WANT, message, sample

M = Cross("X", "Y", 2, 1, 100)
TAPE = Recording(sample()["recording"])
CAPABILITIES = [name for name, _ in WANT["ports"]]
ACTION = campaign(DATA["account"], DATA["slot"])


@pytest.fixture
def desk(tmp_path, kernel_path):
    with Deployment(
        tmp_path / "service", kernel_path, mode="distributed", diagnostics=True
    ) as owner:
        path = tmp_path / "client.json"
        path.write_bytes(encode(profile(owner.client(), owner.mode)))
        path.chmod(0o600)
        with Session.connect(path) as session:
            yield owner, session.world("paper"), session


def operate(owner, run, action, key, **changes):
    current = {"receipt": run.receipt, "progress": run.result()}
    request = review(current, action, key, **changes)
    result = owner.operate("world", request)
    assert result["trade"] is False and result == owner.operate("world", request)
    return result


def approve(owner, run, maximum=3):
    return operate(
        owner,
        run,
        "approve",
        run.request_id + "Approve",
        account=DATA["account"],
        maximum=maximum,
        expires=time.time_ns() + 300_000_000_000,
    )


def restart(owner, enabled):
    owner.stop("world", crash=True)
    owner.review = ReviewCapabilities.read(enabled)
    owner.start("world")


def test_same_definition_three_actions_and_atomic_recording(desk):
    owner, world, session = desk
    ready = session.ready()["campaign"]
    assert ready["review_capabilities"] == CAPABILITIES
    for key in ("market", "warmup_for", "warmup"):
        assert ready[key] == WANT["ready"][key]
    plan = world.explain(M, data=TAPE, action=ACTION)
    details = plan.details
    assert details["history"] == WANT["ready"]["history"] and not world.requests()
    assert [[x["capability"], x["port"]] for x in details["review"]] == WANT["ports"]
    runs = [
        world.submit(M, data=TAPE),
        world.submit(M, data=TAPE, action=simulate, placement=worker),
        plan.submit(),
    ]
    assert {r.receipt["graph"] for r in runs} == {details["graph"]}
    assert len({r.run for r in runs}) == 3
    evaluation, simulation, candidate = [run.result() for run in runs]
    assert evaluation["rows"] == simulation["rows"] == candidate["rows"]
    assert simulation["orders"] == candidate["simulation"]["orders"] == WANT["orders"]
    assert not candidate["orders"] and not candidate["account"]["members"]
    assert candidate["state"] == "candidate" and not candidate["allowed"]
    assert candidate["simulation"]["preparation"] == WANT["preparation"]
    for observed in runs:
        summary = observed.summary()
        assert summary["input_ready"] and summary["preparation"] == WANT["preparation"]
        assert summary["hold_row"] is None and summary["first_valid"] == WANT["first"]
        assert summary["seq"] == 41 and summary["intent"] == "unavailable"
    assert runs[-1].summary()["recording"] == dict(
        simulated_commands=3,
        simulated_fills=1,
        recorded_fills=0,
        cancel_requests=0,
        cancel_confirmations=0,
        account_reserved_lots=0,
        confirmed_slot_net=WANT["attribution"]["draft"],
        exclusion_estimate=WANT["attribution"]["exclusion_estimate"],
        venue_responses=None,
    )
    assert candidate["applied_positions"] == WANT["last"]
    assert candidate["first_difference"] is None
    assert candidate["support"]["scope"]["observed"]["by_market"] == WANT["received"]
    assert not candidate["trade"]
    typed = session.submit_campaign(Campaign(M, TAPE, "joint", "side"), request_id="explicit")
    assert typed["progress"]["rows"] == candidate["rows"]
    run = runs[-1]
    with pytest.raises(Failure, match="missing_approval"):
        operate(owner, run, "activate", "premature")
    with pytest.raises(Failure, match="outside_approval"):
        approve(owner, run, 2)
    approve(owner, run)
    approved = run.result()
    assert approved["state"] == "approved" and not approved["allowed"] and not approved["posted"]
    operate(owner, run, "activate", "activate")
    assert not run.result()["allowed"]
    owner.operate("dag", {"op": "hold_stage", "stage": "first_record"})
    first = run.resume().result()
    assert first["account"]["summary"] == WANT["first_record"]
    assert first["posted"] == WANT["postings"][:2]
    owner.operate("dag", {"op": "hold_stage", "stage": None})
    final = run.resume().result()
    assert final["complete"] and not final["trade"]
    assert final["posted"] == WANT["postings"]
    assert final["orders"] == WANT["orders"]
    actual = final["account"]
    assert actual["valuation_source"]["market"] == WANT["final_market"]
    assert actual["valuation_source"]["seq"] == WANT["final_seq"]
    assert actual["summary"] == WANT["account"]
    assert actual["ledger"]["cash_available"] == WANT["cash_available"]
    assert run.resume().result() == final
    current = run.status()
    assert current["recording"]["recorded_fills"] == 1
    assert current["recording"]["account_reserved_lots"] == 1
    assert current["recording"]["confirmed_slot_net"] is WANT["attribution"]["pending"]
    assert not actual["ledger"]["reconciled"]
    assert not current["hold"] and "Supply" not in current["next"]


@pytest.mark.parametrize(
    "bad", [["unknown"], ["attribution", "attribution"], True, None, [["shared_limit"]]]
)
def test_operator_declares_distinct_known_capabilities(bad):
    with pytest.raises(Failure, match="invalid_configuration"):
        ReviewCapabilities.read(bad)


def test_missing_consumer_has_location_and_does_not_block_evaluation_or_simulation(desk):
    owner, world, session = desk
    for name, path in WANT["ports"]:
        enabled = [c for c in CAPABILITIES if c != name]
        restart(owner, enabled)
        assert session.ready()["campaign"]["review_capabilities"] == enabled
        for submit in (
            lambda: world.submit(M, data=TAPE, action=ACTION),
            lambda: session.submit_campaign(
                Campaign(M, TAPE, "joint", "other"), request_id="legacy"
            ),
        ):
            with pytest.raises(Failure, match="unsupported_capability") as exc:
                submit()
            assert exc.value.context == dict(capability=name, port=path)
        assert world.requests() == ()
        if name == "partial_quotes":
            assert world.explain(Quotes("X", 5, 12, 2, 1), action=ACTION).details["history"] == 60
    restart(owner, [])
    assert session.ready()["campaign"]["review_capabilities"] == []
    with pytest.raises(Failure) as exc:
        world.explain(M, data=TAPE, action=ACTION)
    assert exc.value.context == dict(capability="alignment", port="inputs.alignment")
    assert world.submit(M, data=TAPE).result()["complete"]
    assert world.submit(M, data=TAPE, action=simulate).result()["orders"] == WANT["orders"]
    owner.stop("world", crash=True)
    unknown = session.ready()["campaign"]
    assert (
        not unknown["available"] and unknown["review_capabilities"] == WANT["ready"]["unobserved"]
    )


def test_capability_loss_before_record_keeps_stop_and_never_invents_a_fill_price(desk):
    owner, world, _ = desk
    run = world.submit(M, data=TAPE, action=ACTION)
    approve(owner, run)
    operate(owner, run, "activate", "go")
    owner.operate("dag", {"op": "hold_stage", "stage": "first_record"})
    before = run.resume().result()
    restart(owner, [c for c in CAPABILITIES if c != "partial_quotes"])
    owner.operate("dag", {"op": "hold_stage", "stage": None})
    held = run.resume().result()
    assert not held["allowed"] and held["state"] == "unsupported_capability"
    assert held["missing_capability"] == dict(capability="partial_quotes", port="output.partial")
    assert held["posted"] == before["posted"]
    operate(owner, run, "stop", "stop", scope="strategy")
    stopped = run.resume().result()
    assert stopped["state"] == "withdrawn" and stopped["complete"]
    with pytest.raises(Failure, match="invalid_order"):
        operate(owner, run, "notice", "unpriced", notice="F8")
    assert run.result()["account"]["summary"] == WANT["first_record"]


def test_replay_only_standing_and_unqualified_timing(desk):
    owner, world, _ = desk
    market, order, t, price, lots = DATA["standing"]
    tape = TAPE.wire()
    tape["config"]["capacity"] = 8
    tape["events"].insert(
        0, dict(type="standing", market=market, order=order, at=[t] * 3, price=price, lots=lots)
    )
    tape["events"].append(message(DATA["extra_fill"]))
    run = world.submit(M, data=Recording(tape), action=ACTION)
    result = run.result()
    assert result["state"] == WANT["standing"] and not result["allowed"]
    assert result["simulation"]["new_fills"] == 2 and not result["orders"]
    assert result["rows"][-1]["markets_state"][1][1] == 1
    assert result["account"]["members"] == []
    with pytest.raises(Failure, match="replay_only"):
        approve(owner, run, 8)
    required = campaign("joint", "budget", load=Load(budget_us=DATA["budget_us"]))
    timing = world.submit(M, data=TAPE, action=required).result()
    assert timing["state"] == WANT["required"] and timing["evaluation"] == "candidate"
    assert timing["support"]["current"]["socket"] is None
    with pytest.raises(Failure, match="unsupported_capability") as exc:
        world.explain(Target("X", 1, 1), data=TAPE, action=ACTION)
    assert exc.value.context == dict(capability="review_policy", port="review.policy")


def test_registered_handler_uses_the_same_checked_arguments_and_state(desk):
    owner, world, _ = desk
    with pytest.raises(Failure, match="no_artifact"):
        world.submit(handler(two), action=ACTION)
    world.register(two)
    waiting = world.submit(handler(two), action=ACTION).result()
    assert waiting["state"] == "evaluation_failed"
    assert waiting["rows"][-1]["blocked"] == "cancel_pending" and not waiting["orders"]
    tape = example(gap=False)
    tape["events"].insert(4, dict(type="cancel_final", at=[35] * 3, id="C9", cumulative=0))
    ready = Recording(tape)
    trial = world.submit(handler(two), action=simulate, data=ready).result()
    run = world.submit(handler(two), action=ACTION, placement=worker, data=ready)
    candidate = run.result()
    assert candidate["state"] == "candidate"
    assert candidate["simulation"]["orders"] == trial["orders"]
    assert all(
        a.get("private") == b.get("private")
        for a, b in zip(candidate["rows"], trial["rows"], strict=True)
    )
    calls = [call for r in candidate["rows"] for call in r.get("calls", [])]
    assert len({call["key"] for call in calls}) == 5
    simulated = [c for r in trial["rows"] for c in r.get("calls", [])]
    assert all(
        a["key"] != b["key"] and a["result"] == b["result"]
        for a, b in zip(calls, simulated, strict=True)
    )
    approve(owner, run, 5)
    operate(owner, run, "activate", "apply")
    assert run.resume().result()["orders"] == trial["orders"]
    effects = run.status()["recording"]
    assert effects["cancel_requests"] == effects["cancel_confirmations"] == 1


def test_common_limit_keeps_reserved_lots_at_stop_and_rejects_an_unissued_price(desk):
    owner, world, _ = desk
    west = world.submit(M, data=TAPE, action=ACTION)
    east = world.submit(Quotes("X", 5, 12, 2, 1), action=campaign("joint", "side"))
    a, b = DATA["capacity_pair"]
    approve(owner, west, a)
    approve(owner, east, b)
    operate(owner, west, "activate", "startWest")
    with pytest.raises(Failure, match=WANT["capacity_pair"]):
        operate(owner, east, "activate", "startEast")
    assert east.result()["state"] == "approved"
    owner.operate("dag", {"op": "hold_stage", "stage": "first_record"})
    before = west.resume().result()
    assert before["account"]["allocation"]["charged"] == a
    operate(owner, west, "stop", "stopWest", scope="strategy")
    owner.operate("dag", {"op": "hold_stage", "stage": None})
    stopped = west.resume().result()
    assert stopped["account"]["summary"] == WANT["first_record"]
    assert stopped["account"]["allocation"]["charged"] == 2
    operate(owner, east, "activate", "startEast")
    assert east.result()["account"]["allocation"]["charged"] == b + 2
    with pytest.raises(Failure, match="invalid_order"):
        operate(owner, west, "notice", "lateWest", notice="F8")
    assert west.result()["posted"] == before["posted"]
    assert east.resume().result()["complete"]
    assert west.status()["recording"]["recorded_fills"] == 0


def test_missing_peer_and_expired_peer_do_not_count_as_ready(desk):
    _, world, _ = desk
    for extra in (False, True):
        tape = TAPE.wire()
        if extra:
            tape["events"].append(message(DATA["stale"]))
        else:
            tape["events"] = tape["events"][:1]
        run = world.submit(M, data=Recording(tape), action=ACTION)
        summary = run.summary()
        assert summary["hold_row"] == len(tape["events"])
        assert summary["hold"] == "alignment" and not summary["input_ready"]
        assert summary["first_valid"] == (WANT["first"] if extra else None)
        assert summary["state"] == "evaluation_failed"


def test_only_a_reconciled_slot_reports_recording_attribution(desk):
    owner, world, _ = desk
    tape = TAPE.wire()
    tape["events"] = tape["events"][: WANT["closed_at"]]
    run = world.submit(M, data=Recording(tape), action=ACTION)
    approve(owner, run)
    operate(owner, run, "activate", "activate")
    assert run.status()["recording"]["confirmed_slot_net"] is None
    complete = run.resume()
    account = complete.result()["account"]
    assert account["ledger"]["reconciled"] and account["summary"] == WANT["closed_account"]
    summary = complete.summary()
    assert summary["recording"]["confirmed_slot_net"] == WANT["attribution"]["reconciled"]
    assert summary["recording"]["exclusion_estimate"] is None
    assert summary["measured_pnl"] is None and not summary["live"]
    sibling = world.submit(M, data=TAPE, action=campaign("joint", "second"))
    assert sibling.status()["recording"]["confirmed_slot_net"] is None
    assert sibling.result()["account"]["summary"] == WANT["closed_account"]


def test_first_pair_expired_is_a_real_hold_even_if_a_later_pair_is_ready(desk):
    _, world, _ = desk
    events = [message(row) for row in DATA["expired_pair"]]
    expected = WANT["expired_pair"]
    for cut in (expected["hold_row"], len(events)):
        tape = TAPE.wire()
        tape["events"] = events[:cut]
        run = world.submit(M, data=Recording(tape), action=ACTION)
        summary = run.summary()
        recovered = cut >= expected["first_valid"][-1]
        assert summary["first_valid"] == (expected["first_valid"] if recovered else None)
        assert summary["hold"] == "alignment"
        for key in ("preparation", "hold_row", "input_ready"):
            assert summary[key] == expected[key]
        assert summary["state"] == "evaluation_failed"
        timing = run.trace()["trace"]["timing"]
        assert (timing["first_judgment_ns"] is not None) == recovered
