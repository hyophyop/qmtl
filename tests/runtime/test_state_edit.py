"""Editable public parts remain scoped to the receiving full-buy program."""

import pytest
from qmtl import (
    Failure,
    Program,
    Quotes,
    boolean,
    choose,
    full,
    inventory,
    lots,
    minutes,
    quote,
    read_strategy,
    state,
    ticks,
    unchanged,
)
from qmtl_runtime.requirements import history_for
from qmtl_runtime.transport import encode

from examples.python.event_rules import bar_age, edit_state, goal, pair, reactions
from examples.python.operations import handler, repeated
from scripts.state_edit_cases import DATA, VARIANTS, WANT, declaration, tape, verify


@pytest.mark.parametrize("stage", ["original", *VARIANTS])
def test_first_changes_at_each_edit_and_replay_mode(engine, stage):
    source = bar_age().export()
    p = read_strategy(source)
    prev, expr = p.update_for(DATA["name"])
    assert prev == state("previous", False)
    assert p.replace_update(prev, expr).with_output("buy", p.output_for("buy")).export() == source
    result = p if stage == "original" else edit_state(p, stage)
    assert p.export() == source
    assert result.wire() == declaration(stage)
    assert read_strategy(result.export()).export() == result.export()
    args = dict(strategy=result.wire(), recording=tape())
    ref = engine("strategyReplay", evaluation="reference", **args)
    assert ref == engine("strategyReplay", evaluation="incremental", **args)
    rows = ref["rows"]
    verify(rows, stage)
    if stage == "edited":
        assert [name for name, *_ in result.wire()["ports"]] == WANT["ports"]
        for n in DATA["checkpoints"]:
            short = dict(args["recording"], events=args["recording"]["events"][:n])
            prefix = engine(
                "strategyReplay", evaluation="incremental", strategy=result.wire(), recording=short
            )
            assert prefix["rows"] == rows[:n]


def test_editing_expanded_template_infers_only_the_inputs_still_used():
    template = Quotes("X", 5, 12, 2, 1)
    source = template.expand()
    assert history_for(source.wire()) == 60
    buy = source.output_for("buy")
    previous = state("previous", True)
    seven = minutes("X").closed(7).range_ticks() <= ticks(5)
    changed = source.add_update(previous, seven).with_output("buy", full())
    assert history_for(changed.wire()) == 7
    assert changed.wire()["ports"] == [["X.minute", "closed.minute", "bars"]]
    assert changed.with_output("buy", buy) == source.add_update(previous, seven)
    changed = changed.replace_update(state("previous", False), inventory("X") >= lots(1))
    assert changed.update_for("previous")[0].initial is False
    assert history_for(changed.wire()) == 0
    assert [port[0] for port in changed.wire()["ports"]] == ["X.inventory"]
    assert source == template.expand()


def test_existing_behavior_is_preserved_and_conflicts_cannot_erase_policy():
    for original, slot in [(reactions(), "cold"), (repeated().share_calls(), "previous")]:
        raw = original.wire()
        p = Program.read(original.export())
        original_slot, old = p.update_for(slot)
        new = p.add_update(state("audit", False), old)
        new = new.replace_update(original_slot, original_slot.value & old)
        updated = new.with_output("buy", choose(old, p.output_for("buy"), full()))
        wire = updated.wire()
        assert wire["triggers"] == raw["triggers"]
        for key in ("ttl_ms", "expiry", "reset_on_expiry", "share_calls"):
            assert wire["decision"].get(key) == raw["decision"].get(key)
        assert original.wire() == raw
        assert updated.export() == read_strategy(updated.export()).export()
    shared = repeated().share_calls().with_output("buy", full())
    with pytest.raises(Failure, match="missing_port"):
        shared.replace_update(state("previous", True), boolean(False))


def invalid_edit(kind, p):
    prev, _ = p.update_for("previous")
    missing = state("absent", False)
    if kind == "read_missing":
        return p.update_for(missing.name)
    if kind == "replace_missing":
        return p.replace_update(missing, boolean(False))
    if kind == "add_twice":
        return p.add_update(prev, boolean(False))
    if kind == "other_output":
        return p.output_for("sell")
    if kind == "write_other":
        return p.with_output("sell", full())
    if kind == "wrong_update":
        return p.replace_update(prev, ticks(2))
    if kind == "wrong_output":
        return p.with_output("buy", unchanged())
    if kind == "unowned":
        return p.with_output("buy", choose(missing.value, full(), full()))
    if kind == "other_market":
        return p.replace_update(prev, quote("Y").ask >= ticks(2))
    example, part = kind.split("_")
    source = {"close": goal, "partial": pair, "handler": handler}[example]()
    if part == "output":
        return source.with_output("buy", full())
    return source.add_update(prev, boolean(True))


@pytest.mark.parametrize("kind,code,port", WANT["invalid"])
def test_refuse_unsupported_edits_and_keep_original(kind, code, port):
    p = bar_age()
    original = p.export()
    with pytest.raises(Failure) as e:
        invalid_edit(kind, p)
    assert (e.value.code, e.value.context["port"]) == (code, port)
    assert p.export() == original


@pytest.mark.parametrize("name", [None, "", [], 1, "two names"])
def test_parse_untrusted_names_before_reading_typed_parts(name):
    p = bar_age()
    for read in (p.output_for, p.update_for):
        with pytest.raises(Failure, match="invalid_input"):
            read(name)


def test_maximum_unique_writes_is_preserved_and_unchanged_after_overflow():
    p = bar_age()
    for i in range(31):
        p = p.add_update(state(f"flag{i}", False), boolean(True))
    saved = p.export()
    with pytest.raises(Failure, match="buffer_limit"):
        p.add_update(state("extra", False), boolean(True))
    assert p.export() == saved == encode(p.wire())
    assert p.replace_update(state("flag7", True), boolean(False)).export() != saved
