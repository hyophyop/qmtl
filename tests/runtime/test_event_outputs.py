"""Editing a received event rule preserves ordering, scope and observable output."""

import pytest
from qmtl import (
    Failure,
    choose,
    closed_bar,
    full,
    lots,
    on_either,
    quote,
    read_strategy,
    ticks,
    unchanged,
)
from qmtl_runtime.transport import encode

from examples.python.event_rules import reconnect_pair, reconnect_target
from scripts.event_cases import FORMS, observations, original, tape
from scripts.event_output_cases import (
    DATA,
    WANT,
    expected,
    invalid,
    recording,
    renamed,
    source,
    verify,
)


def read(raw):
    return read_strategy(encode(raw))


@pytest.mark.parametrize("kind", ["target", "pair"])
@pytest.mark.parametrize("rename", [False, True])
def test_accessors_round_trip_and_deduce_inputs_without_market_literals(kind, rename):
    def build(raw):
        return renamed(raw) if rename else raw

    raw = build(source(kind))
    original = read(raw)
    if kind == "target":
        saved = reconnect_target(original, preserve=True)
        edited = reconnect_target(original)
    else:
        rule, old = original.either_change()
        assert [rule.primary.market, rule.peer.market] == raw["markets"]
        assert rule.ttl_ms == DATA["pair"]["ttl_ms"]
        assert rule.emit(old) == original
        saved = reconnect_pair(original)
        edited = reconnect_pair(original, ttl_ms=DATA["pair"]["replace_ttl_ms"])
    assert original.wire() == raw and saved.export() == original.export()
    assert edited.wire() == build(expected(kind))
    assert read_strategy(edited.export()) == edited
    assert read_strategy(edited.export()).expand().wire() == edited.wire()


def test_template_and_full_output_are_still_separate():
    assert reconnect_target(read(original("A")), preserve=True).wire() == FORMS["A"]
    assert reconnect_pair(read(original("M"))).wire() == FORMS["M"]
    for kind in ("target", "pair"):
        with pytest.raises(Failure, match="invalid_port"):
            read(source(kind)).output_for("buy")


@pytest.mark.parametrize("name,code,port", WANT["invalid"])
def test_incompatible_access_and_import(name, code, port):
    action, raw = invalid(name)
    with pytest.raises(Failure) as failure:
        strategy = read(raw).expand()
        if action == "keep_target":
            strategy.closed_target()
        elif action == "keep_pair":
            strategy.either_change()
    assert (failure.value.code, failure.value.context.get("port")) == (code, port)


def test_reconnection_runs_the_same_checks_on_public_expressions():
    bar, original = read(source("target")).closed_target()
    pair, change = read(source("pair")).either_change()
    bad = {
        "ticks_in_target": lambda: bar.target(bar.close),
        "full_in_partial": lambda: pair.emit(full()),
        "foreign_bar": lambda: bar.target(
            choose(closed_bar("Z").close >= ticks(1), lots(1), original)
        ),
        "foreign_quote": lambda: pair.choose(quote("Z").ask >= ticks(2), change, unchanged()),
        "negative": lambda: bar.target(choose(bar.close >= ticks(1), lots(-1), original)),
        "no_close": lambda: bar.target(lots(0)),
        "no_peer": lambda: pair.choose(pair.primary.ask >= ticks(2), unchanged(), unchanged()),
        "zero_ttl": lambda: on_either(pair.primary, pair.peer, ttl_ms=0),
    }
    for name, code, port in WANT["invalid"]:
        if name in bad:
            with pytest.raises(Failure) as failure:
                bad[name]()
            assert (failure.value.code, failure.value.context.get("port")) == (code, port), name


def replay(engine, program, rec):
    def run(mode):
        return engine("strategyReplay", strategy=program.wire(), recording=rec, evaluation=mode)

    reference = run("reference")
    assert reference == run("incremental")
    return reference["rows"]


def test_target_correction_changes_the_intent_before_releasing_capacity(engine):
    base = read(source("target"))
    edited = reconnect_target(base)
    for i, (data, case) in enumerate([(tape("A"), "bar"), (recording("target"), "with_quote")]):
        old = observations(replay(engine, base, data))
        rows = replay(engine, edited, data)
        verify("target", rows, case)
        diff = next(
            n for n, (a, b) in enumerate(zip(old, observations(rows), strict=True), 1) if a != b
        )
        assert diff == WANT["target"]["first_difference"][i]


def test_new_ask_input_expiry_and_two_receive_orders(engine):
    base = read(source("pair"))
    data = recording("pair")
    assert observations(replay(engine, base, data)) == WANT["pair"]["original"]
    for reverse, tag, case in [
        (False, "replace_ttl_ms", "edited"),
        (False, "boundary_ms", "boundary"),
        (True, "replace_ttl_ms", "reordered"),
    ]:
        edited = reconnect_pair(base, ttl_ms=DATA["pair"][tag])
        verify("pair", replay(engine, edited, recording("pair", reverse=reverse)), case)
