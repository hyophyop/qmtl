"""Role edits preserve the inputs, permissions and state of a checked strategy."""

import pytest
from qmtl import (
    Cross,
    Failure,
    Quotes,
    Target,
    bid,
    full,
    lots,
    on,
    quote,
    read_strategy,
)
from qmtl_runtime.transport import encode

from scripts.market_role_cases import ROLES, WANT, failures, recording, source, verify


def read(name):
    return read_strategy(encode(source(name)))


@pytest.mark.parametrize("name", ROLES)
def test_rebind_both_ways_and_preserve_non_market_names(name):
    program = read(name)
    old = program.markets()
    assert old == tuple(source(name)["markets"])
    assert program.with_markets(*old).export() == program.export()
    edited = program.with_markets(*ROLES[name])
    assert edited.markets() == tuple(ROLES[name])
    assert [p[0] for p in edited.wire()["ports"]] == WANT["ports"][name]
    assert edited.wire()["triggers"] == source(name)["triggers"]
    assert read_strategy(edited.export()) == edited
    assert edited.with_markets(*old).export() == program.export()
    assert program.wire() == source(name)
    d = edited.wire()["decision"]
    if name == "names":
        assert d["updates"] == [
            ["X", False, ["ge@1", ["read", "buy.ask"], ["ticks", 8]]],
            ["read", False, ["previous", "X"]],
        ]
        assert d["output"][1] == ["previous", "read"]
        assert d["reset_on_expiry"] == ["X"] and d["slot"] == "buy"
    if name == "mixed":
        assert d["share_calls"] == "identical@1" and d["updates"][1][2][1][1] == [
            "desk.half_edge",
            1,
            "floor_div",
            2,
        ]
    if name == "handler":
        assert (
            d["state"] == ["is_fill", False] and d["handler"] == source(name)["decision"]["handler"]
        )
        assert d["inputs"][1] == ["read", "read.bid"]
    if name == "aligned":
        assert d["alignment"] == "same_time"
        assert d["output"][1][1:] == [["read", "A.ask"], ["read", "Z.bid"]]


@pytest.mark.parametrize("args,error", tuple(failures()))
def test_bad_roles_rejected_before_export(args, error):
    name, primary, peer = args
    program = read(name)
    with pytest.raises(Failure) as e:
        program.with_markets(primary, peer)
    assert [e.value.code, e.value.context.get("port")] == error
    assert program.wire() == source(name)


def test_constant_has_a_primary_even_without_read_ports():
    program = on(quote("X")).emit(full())
    assert program.wire()["ports"] == []
    assert read_strategy(program.with_markets("Z").export()).markets() == ("Z",)
    for bad in (False, None, 3, ["X"], "A" * 81):
        with pytest.raises(Failure, match="invalid_input"):
            program.with_markets(bad)


@pytest.mark.parametrize(
    "template,site",
    [
        (Target("label", 9, 8), "compare.lhs"),
        (Quotes("label", 5, 12, 2, 1), "subtract.lhs"),
        (Cross("X", "label", 2, 1, 100), "subtract.lhs"),
        (Cross("label", "X", 2, 1, 100), "subtract.lhs"),
    ],
)
def test_newly_built_program_must_be_importable(template, site):
    with pytest.raises(Failure) as e:
        template.expand()
    assert (e.value.code, e.value.context["port"]) == ("noncausal_input", site)


def test_noncausal_bid_has_same_site_on_import_and_construction():
    def example(market):
        return on(quote(market)).emit(full(bid("buy", quote(market).bid, lots(1))))

    raw = example("X").wire()
    raw["decision"]["output"][2] = ["read", "label.bid"]
    for build in (lambda: example("label"), lambda: read_strategy(encode(raw))):
        with pytest.raises(Failure) as e:
            build()
        assert (e.value.code, e.value.context["port"]) == ("noncausal_input", "buy.price")


@pytest.mark.parametrize("name", ["pair", "target", "amount"])
def test_rebound_input_timing_and_decision_attribution(engine, name):
    def replay(program, *, rename=False):
        data = recording(name, rename=rename)

        def run(mode):
            return engine(
                "strategyReplay", strategy=program.wire(), recording=data, evaluation=mode
            )

        result = run("reference")
        assert run("incremental") == result
        return result["rows"]

    original = read(name)
    edited = original.with_markets(*ROLES[name])
    before = replay(original)
    moved = replay(edited, rename=True)
    verify(name, before, original=True)
    verify(name, moved)
    assert [r.get("reserved") for r in moved] == [r.get("reserved") for r in before]
    if name == "pair":
        verify(name, replay(edited), swap=True)
    assert replay(original) == before
