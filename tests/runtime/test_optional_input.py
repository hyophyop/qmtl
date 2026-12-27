"""Exercise observed eligibility through declaration, replay, negotiation and restart."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from qmtl import (
    Failure,
    Full,
    Missing,
    Observed,
    Ready,
    Recording,
    Ticks,
    explain,
    operation,
    read_strategy,
    simulate,
    worker,
)
from qmtl.strategy_features import unsupported
from qmtl_runtime.invocations import Accepted, Pending
from qmtl_runtime.requirements import FEATURES, requirements
from qmtl_runtime.transport import encode

from examples.python.operations import confirm_bid
from examples.python.optional_input import guarded, watch
from scripts.optional_input_cases import DATA, WANT, absence, bars, declaration, verify
from scripts.trace_comparison_cases import summary


def play(engine, raw, recording):
    assert engine("strategyPlan", strategy=raw)["logical"] == raw
    args = dict(strategy=raw, recording=recording)
    a = engine("strategyReplay", evaluation="reference", **args)
    b = engine("strategyReplay", evaluation="incremental", **args)
    assert a == b
    return a["rows"]


def test_observed_type_requires_an_explicit_handling_rule():
    assert watch.package() == dict(semantic=DATA["observed"], checks=WANT["registered"])
    for (prior, argument, price), (later, order) in WANT["registered"]:
        value = Ready(argument[1]) if argument[0] == "ready" else Missing(argument[2])
        expected = Full.bid("buy", Ticks(price), order[-1]) if order[0] == "bid" else Full.empty()
        assert watch(prior, value, Ticks(price)) == (later, expected)
    for op, invalid in [
        (watch, False),
        (watch, Ready(1)),
        (confirm_bid, Ready(True)),
        (confirm_bid, Missing(0)),
    ]:
        with pytest.raises(Failure, match="type_mismatch"):
            op(True, invalid, Ticks(4))
    with pytest.raises(Failure):
        Missing(False)

    def skip(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
        desired = Full.bid("buy", price, 1) if previous and eligible else Full.empty()
        return eligible, desired

    def retain(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
        if isinstance(eligible, Missing):
            return previous, Full.empty()
        ok = eligible.value
        desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
        return ok, desired

    def shadow(Missing):
        def hidden(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
            if isinstance(eligible, Missing):
                return False, Full.empty()
            ok = eligible.value
            desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
            return ok, desired

        return hidden

    for unsafe in (skip, retain, shadow(Ready)):
        with pytest.raises(Failure, match="unsupported_operation"):
            operation("test.unchecked", version=1)(unsafe)


@pytest.mark.parametrize("kind,handler", [("required", confirm_bid), ("observed", watch)])
def test_clocks_commands_and_call_positions(engine, kind, handler):
    program = guarded(handler)
    raw = declaration(kind)
    assert program.wire() == raw and read_strategy(program.export()) == program
    verify(play(engine, raw, bars.tape()), kind)


@pytest.mark.parametrize("kind,end", DATA["other_missing"])
def test_missing_end_and_required_price(engine, kind, end):
    data = absence(kind)
    raw = declaration()
    first = play(engine, raw, data)[0]
    assert first["calls"][0]["arguments"] == [False, ["missing", "closed.minute", end], 4]
    raw["decision"]["inputs"][1] = bars.WANT["term"]
    raw["ports"] = raw["ports"][1:]
    held = play(engine, raw, data)[0]
    assert [held["intent"], held["private"]["version"], len(held.get("calls", []))] == WANT[
        "missing_price"
    ]


def test_faults_and_alignment_are_not_optional(engine):
    raw = declaration()
    malformed = dict(raw, markets=["X", "Y"])
    with pytest.raises(Failure):
        read_strategy(encode(malformed))
    assert "logical" not in engine("strategyPlan", strategy=malformed)
    inputs = raw["decision"]["inputs"]
    bad = ["add@1", ["ticks", 2**63 - 1], ["ticks", 1]]
    inputs[0] = ["and@1", ["ge@1", bad, ["ticks", 0]], inputs[0]]
    with pytest.raises(Failure, match="overflow"):
        play(engine, raw, absence("gap"))


def test_all_feature_subsets_locate_the_first_consumer():
    raw = declaration()
    assert requirements(raw).history == 2
    assert explain(guarded())["required_features"] == WANT["uses"]
    for mask in range(1 << len(FEATURES)):
        missing = frozenset(f for i, f in enumerate(FEATURES) if mask & (1 << i))
        first = next((r for r in WANT["uses"] if r[0] in missing), None)
        got = unsupported(missing, dict(op="submit", dag=dict(strategy=raw)))
        assert ([got.feature, got.consumer] if got else None) == first
        registration = unsupported(missing, dict(op="register_operation", package=watch.package()))
        if "operations@1" in missing:
            assert registration.context == {"port": "operations@1"}
        elif WANT["registration"][1] in missing:
            assert [registration.stage, registration.feature, registration.consumer] == WANT[
                "registration"
            ]
        else:
            assert registration is None


def request(argument):
    req = json.loads(Path("contracts/fixtures/operations.json").read_bytes())["input"]["pending"]
    return dict(req, operation=DATA["observed"], arguments=[True, argument, 4])


@pytest.mark.parametrize("argument", DATA["invalid"])
def test_reject_bad_observation_before_matching(argument):
    with pytest.raises(Failure) as err:
        Pending.read(request(argument))
    assert [err.value.code, err.value.context["port"]] == WANT["rejection"]


def test_equal_results_do_not_make_observations_interchangeable():
    _, args, target = deepcopy(WANT["calls"][2])
    raw = request(args[1])
    pending = Pending.read(raw)
    reply = deepcopy(dict(raw, received=18, result=target))
    raw["arguments"][1][2] = 0
    for change in (["ready", False], ["missing", "closed.minute", 0], ["missing", "other", 60000]):
        assert pending.receive(dict(reply, arguments=[True, change, 4])) is pending
    accepted = pending.receive(reply)
    assert isinstance(accepted, Accepted)
    evidence = accepted.evidence()
    assert evidence["arguments"] == reply["arguments"]
    evidence["arguments"][1][2] = 0
    assert not pending.verifies(evidence) and pending.verifies(accepted.evidence())


def test_unsupported_and_unverified_handlers_cannot_bind_or_submit(world):
    _, w = world
    client = w._session
    stage, tag, consumer = WANT["registration"]
    client._missing |= {tag}
    with pytest.raises(Failure, match="unsupported_capability") as err:
        w.register(watch)
    assert err.value.stage == stage and err.value.context == dict(port=tag, consumer=consumer)
    w.register(confirm_bid)
    data = Recording(bars.tape())
    with pytest.raises(Failure, match="unsupported_capability") as err:
        w.submit(guarded(), data=data, request_id="same")
    assert err.value.stage == stage and err.value.context == dict(
        port=tag, consumer=WANT["uses"][-1][1]
    )
    assert not w.requests()
    client._missing -= {tag}
    package = watch.package()
    package["checks"][-1][0][1] = ["ready", False]
    with pytest.raises(Failure, match="verification_failed"):
        client._call(dict(op="register_operation", world="paper", package=package))
    w.register(watch)
    ref = w.registry().handler(watch.spec.name, 1)
    assert ref == watch
    a = w.submit(guarded(confirm_bid), data=data)
    b = w.submit(guarded(ref), data=data, request_id="same")
    with pytest.raises(Failure, match="request_conflict"):
        w.submit(guarded(confirm_bid), data=data, request_id="same")
    assert w.lookup("same").receipt == b.receipt
    verify(a.result()["rows"], "required")
    verify(b.result()["rows"])
    assert summary(a.compare(b)) == WANT["first"]


@pytest.mark.parametrize("stage", DATA["stops"])
def test_crash_before_or_after_first_missing_result(world, stage):
    owner, w = world
    w.register(watch)
    owner.operate("dag", dict(op="hold_stage", stage=stage))
    run = w.submit(
        guarded(), data=Recording(absence("no_close")), action=simulate, placement=worker
    )
    cut = run.result()
    assert not cut["complete"] and len(cut["rows"]) == int(stage == "first_result")
    owner.stop("dag", crash=True)
    owner.start("dag")
    found = w.lookup(run.request_id)
    assert found.result()["rows"] == cut["rows"]
    final = found.resume().result()
    assert final["complete"] and found.resume().result() == final
    calls = [c for r in final["rows"] for c in r.get("calls", [])]
    assert len(calls) == len(set(c["key"] for c in calls)) == len(WANT["calls"])
    assert calls[0]["arguments"] == [False, ["missing", "closed.minute", 60000], 4]
    assert final["snapshot"]["private"]["version"] == len(calls)
