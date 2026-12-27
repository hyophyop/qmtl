"""Exercise unit boundaries, simultaneous writes and persistent paper commitments."""

from copy import deepcopy

import pytest
from qmtl import (
    Failure,
    Recording,
    boolean,
    explain,
    full,
    lots,
    on,
    quote,
    read_strategy,
    simulate,
    state,
    ticks,
    worker,
)
from qmtl_runtime.checkpoint import checkpoint, restore
from qmtl_runtime.comparison_reply import check
from qmtl_runtime.transport import encode

from examples.python.event_rules import amount_state, edit_amount, reactions
from scripts.amount_state_cases import WANT, declaration, invalid, tape, verify
from scripts.amount_state_cases import state as packed
from scripts.trace_comparison_cases import summary


def test_typed_edit_rechecks_siblings_and_the_unit_even_when_unused(engine):
    original = amount_state()
    saved = original.export()
    program = read_strategy(saved)
    assert explain(program)["required_features"] == WANT["features"]
    assert program.wire() == declaration()
    assert edit_amount(program).wire() == declaration("edit")
    assert program.export() == saved
    clip, assignment = program.update_for("clip")
    assert clip.initial == lots(1) and assignment == lots(2)
    unused = on(quote("X")).update(clip, assignment).emit(full())
    for invalid_rule in (
        lambda: program.add_update(clip, lots(1)),
        lambda: program.replace_update(clip, ticks(1)),
        lambda: unused.replace_update(state("clip", ticks(1)), ticks(1)),
        lambda: program.add_update(state("new", ticks(1)), state("clip", ticks(1)).value),
    ):
        with pytest.raises(Failure) as error:
            invalid_rule()
        assert error.value.context["port"] == "clip"
    assert program.export() == saved
    assert engine("strategyPlan", strategy=program.wire())["logical"] == declaration()


@pytest.mark.parametrize(
    "value", [0, 1, "1", None, ["ticks", 4], boolean(True), quote("X").bid, ticks(2) + ticks(1)]
)
def test_seeds_are_literal_and_qualified(value):
    with pytest.raises(Failure, match="type_mismatch") as error:
        state("last", value)
    assert error.value.context["port"] == "last"


@pytest.mark.parametrize("case,code,port", WANT["invalid"])
def test_refusal_sites_match_the_core(engine, case, code, port):
    raw = invalid(case)
    with pytest.raises(Failure, match=code) as error:
        read_strategy(encode(raw))
    assert error.value.context["port"] == port
    assert engine("strategyPlan", strategy=raw) == {"rejected": code, "port": port}


def play(engine, raw, recording):
    def run(mode):
        return engine("strategyReplay", strategy=raw, recording=recording, evaluation=mode)

    reference = run("reference")
    assert run("incremental") == reference
    return reference


def test_each_write_reads_the_same_prior_state_on_fills_and_expiry(engine):
    for version in ("original", "edit"):
        result = play(engine, declaration(version), tape())
        assert result["state"]["private"] == result["rows"][-1]["private"]
        verify(result["rows"], edited=version == "edit")
    first = play(engine, declaration("unready"), tape())["rows"][0]
    assert first["private"] == packed(WANT["missing_first"])


def test_overflow_fails_the_event_in_both_modes(engine):
    raw = declaration("overflow")
    data = tape()
    first = dict(data, events=data["events"][: WANT["overflow_at"] - 1])
    assert play(engine, raw, first)["state"]["private"]["values"]["trail"] == ["ticks", 2**63 - 1]
    for mode in ("reference", "incremental"):
        with pytest.raises(Failure, match="overflow"):
            engine("strategyReplay", strategy=raw, recording=data, evaluation=mode)


def test_recovery_checks_the_declared_unit_even_with_a_consistent_cut(engine):
    raw = declaration()
    result = play(engine, raw, tape())
    final = result["state"]
    rows = result["rows"]

    def saved():
        return encode(checkpoint("program", final, rows))

    assert restore(saved(), "program", rows, strategy=raw) == final
    for item in (final, rows[-1]):
        item["private"]["values"]["last"][0] = "lots"
    with pytest.raises(Failure, match="recovery_required"):
        restore(saved(), "program", rows, strategy=raw)


def test_unsupported_world_gets_neither_a_request_nor_a_private_file(world):
    _, w = world
    feature, path = WANT["features"][-1]
    w._session._missing |= {feature}
    with pytest.raises(Failure, match="unsupported_capability") as error:
        w.submit(amount_state(), data=Recording(tape()))
    assert error.value.context == {"port": feature, "consumer": path}
    assert not w.requests()
    assert feature not in dict(explain(reactions())["required_features"])


@pytest.mark.parametrize("stop,n", [("first_record", 2), ("first_expiry", 7)])
def test_cross_cut_preserves_the_prior_bid_and_one_command_per_effect(world, stop, n):
    owner, w = world
    data = Recording(tape())
    original = amount_state()
    expected = w.submit(original, data=data, request_id="observed")
    changed = w.submit(edit_amount(original), data=data)
    report = expected.compare(changed)
    assert summary(report) == WANT["compare"]
    bad = deepcopy(report)
    bad["first"]["private"]["left"]["values"]["clip"][0] = "ticks"
    with pytest.raises(Failure, match="invalid_response"):
        check(bad, expected.receipt, changed.receipt)
    with pytest.raises(Failure, match="request_conflict"):
        w.submit(edit_amount(original), data=data, request_id="observed")
    owner.operate("dag", dict(op="hold_stage", stage=stop))
    running = w.submit(original, data=data, action=simulate, placement=worker)
    prefix = running.result()["rows"]
    assert len(prefix) == n
    owner.stop("dag", crash=True)
    owner.start("dag")
    recovered = w.reopen(str(running.reference()))
    assert recovered.receipt == running.receipt
    result = recovered.resume().result()
    assert result == recovered.resume().result()
    assert result["complete"] and not result["trading"]
    assert result["rows"] == expected.result()["rows"]
    assert prefix == result["rows"][:n]
    assert result["orders"] == expected.result()["hypothetical"]
    verify(result["rows"])
