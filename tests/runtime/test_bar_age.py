"""Cross-check every demanded bounded window with its own clock and policy."""

import pytest
from qmtl import (
    Failure,
    Program,
    Recording,
    boolean,
    choose,
    full,
    minutes,
    on,
    op,
    quote,
    state,
    ticks,
)
from qmtl_runtime.requirements import history_for
from qmtl_runtime.transport import encode

from examples.python.event_rules import bar_age
from examples.python.operations import confirm_bid, half_edge
from scripts.bar_age_cases import (
    DATA,
    WANT,
    declaration,
    evidence,
    invalid,
    tape,
    verify,
)


def play(engine, program, data=None):
    raw = program.wire()
    assert engine("strategyPlan", strategy=raw)["logical"] == raw
    args = dict(strategy=raw, recording=tape() if data is None else data)
    a = engine("strategyReplay", evaluation="reference", **args)
    b = engine("strategyReplay", evaluation="incremental", **args)
    assert a == b
    return a["rows"]


def width(age=62000, count=2):
    return minutes("X").closed(count).allow_previous(max_age_ms=age).range_ticks()


@pytest.mark.parametrize("age,variant", [(None, "strict"), (62000, ""), (61999, "smaller")])
def test_causal_windows_at_every_event(engine, age, variant):
    p = bar_age(age)
    assert p == Program.read(p.export())
    assert history_for(p.wire()) == 2
    rows = play(engine, p)
    verify(rows, variant)
    if not variant:
        assert p.wire() == declaration()
        assert p.window(1).wire() == declaration(count=1)
        assert p.window(1).window(2) == p
        assert play(engine, p.window(1))[0]["bar_windows"][0]["width"] == 7
        assert rows[2]["width"] is None
        assert rows[1]["private"] == rows[4]["private"]


@pytest.mark.parametrize("raw,reason", list(invalid()))
def test_reject_invalid_ages_before_execution(engine, raw, reason):
    before = encode(raw)
    with pytest.raises(Failure) as err:
        Program.read(before)
    assert [err.value.code, err.value.context["port"]] == reason
    assert engine("strategyPlan", strategy=raw) == dict(rejected=reason[0], port=reason[1])
    assert encode(raw) == before


@pytest.mark.parametrize("age", [*DATA["invalid"], 0.5, 2**64])
def test_named_and_typed_ages_check_range(age):
    with pytest.raises(Failure, match="invalid_size") as err:
        minutes("X").closed(2).allow_previous(max_age_ms=age)
    assert err.value.context["port"] == "max_age_ms"
    with pytest.raises(Failure, match="invalid_size"):
        op("rangeTicks@2", {"bars": minutes("X")}, {"count": 2, "max_age_ms": age})


def test_age_is_required_only_for_the_new_semantics():
    inputs = {"bars": minutes("X")}
    for code, params in (
        ("missing_port", [("count", 2)]),
        ("duplicate_port", [("max_age_ms", 1), ("count", 2), ("max_age_ms", 2)]),
        ("invalid_port", [("age", 2), ("count", 2)]),
    ):
        with pytest.raises(Failure, match=code):
            op("rangeTicks@2", inputs, params)
    with pytest.raises(Failure, match="invalid_port"):
        op("rangeTicks@1", inputs, {"count": 2, "max_age_ms": 1})
    for n, age in ((1, 0), (512, 2**63 - 1)):
        assert op("rangeTicks@2", inputs, {"count": n, "max_age_ms": age}) == width(age, n)


@pytest.mark.parametrize("scenario", ["none", "gap"])
def test_holes_are_never_filled_by_earlier_windows(engine, scenario):
    data = tape()
    data["history"] = [
        b for b in data["history"] if scenario == "gap" and b["at"][0] != DATA["gap_end"]
    ]
    rows = play(engine, bar_age(), data)
    assert evidence(rows[0]) == WANT[scenario]
    assert rows[0]["intent"] == "unavailable" and rows[0]["private"]["version"] == 0
    if scenario == "gap":
        assert evidence(rows[6])[0] == "ready"


def test_age_limits_do_not_leak_into_other_terms_or_unselected_branches(engine):
    x = quote("X")
    right = width() <= ticks(8)
    too_old = width(61999) <= ticks(8)
    exact = minutes("X").closed(2).range_ticks() <= ticks(8)
    unused = width(2**63 - 1, 512) <= ticks(8)
    mixed = (
        on(x)
        .update(state("bounded", False), right)
        .update(state("strict", False), exact)
        .update(state("short", False), too_old)
        .choose(
            choose(boolean(True), right & (width(0, 1) <= ticks(8)), unused),
            full(),
            full(),
        )
    )
    assert history_for(mixed.wire()) == 512
    rows = play(engine, mixed)
    result = rows[1]
    assert [(w["count"], w["max_age_ms"], w["status"]) for w in result["bar_windows"]] == [
        (1, 0, "expired"),
        (2, 61999, "expired"),
        (2, 62000, "ready"),
    ]
    assert result["intent"] == "unavailable"
    assert result["private"]["values"] == dict(bounded=True, strict=False, short=True)
    dead = on(x).choose(boolean(True), full(), choose(unused, full(), full()))
    assert not any("bar_windows" in row for row in play(engine, dead))


def test_expiry_is_relative_to_application_not_receipt_or_required_close(engine):
    data = tape()
    data["events"] = data["events"][:2]
    data["events"][1]["at"] = [62000, 62000, 62001]
    assert evidence(play(engine, bar_age(), data)[1]) == WANT["outcomes"][2]
    data["events"][0]["at"] = [1000] * 3
    assert play(engine, bar_age(1000), data)[0]["bar_windows"][0]["status"] == "ready"
    assert play(engine, bar_age(999), data)[0]["bar_windows"][0]["status"] == "expired"
    # The newest bar and the event share the cut.
    data["config"]["cut"] = 0
    data["history"][-1]["at"] = [0] * 3
    data["events"][0]["at"] = [0] * 3
    assert play(engine, bar_age(0), data)[0]["bar_windows"][0]["status"] == "ready"


def test_handler_and_repeated_calls_use_the_same_observed_window(engine):
    x = quote("X")
    previous = state("previous", False)
    ok = width() <= ticks(8)
    handler = on(x).handle(confirm_bid, state=previous, inputs=(ok, x.bid), slots=("buy",))
    assert handler.window(1).window(2) == handler
    rows = play(engine, handler)
    verify(rows)
    term = half_edge(width()) <= ticks(4)
    shared = on(x).update(previous, term).choose(term, full(), full()).share_calls()
    rows = play(engine, shared)
    assert [evidence(r) if "bar_windows" in r else None for r in rows] == WANT["outcomes"]
    assert len(rows[1]["calls"]) == 1 and not rows[2].get("calls")


def test_old_gateway_refuses_updates_dead_branches_and_handlers_without_writing(world):
    _, w = world
    x = quote("X")
    condition = width() <= ticks(8)
    previous = state("previous", False)
    data = Recording(tape())
    w.register(confirm_bid)
    w._session._missing |= {WANT["feature"]}
    for p in (
        on(x).update(previous, condition).emit(full()),
        on(x).choose(boolean(True), full(), choose(condition, full(), full())),
        on(x).handle(confirm_bid, state=previous, inputs=(condition, x.bid), slots=("buy",)),
    ):
        with pytest.raises(Failure, match="unsupported_capability") as err:
            w.submit(p, data=data, request_id="same")
        assert err.value.context["port"] == WANT["feature"]
    assert not w.requests()
    verify(w.submit(bar_age(None), data=data, request_id="same").result()["rows"], "strict")
    w._session._missing -= {WANT["feature"]}
    plan = w.explain(bar_age(), data=data)
    assert plan.details["history"] == 2
    verify(plan.submit().result()["rows"])


def test_institutional_history_respects_the_anchor_and_supplement_cut(engine):
    data = tape()
    data["config"]["cut"] = 62_000
    data["events"] = data["events"][1:]
    data["history"].pop(0)
    earlier = data["history"].pop(0)

    def prepare(program, extra=()):
        return engine(
            "campaignPrepare", strategy=program.wire(), recording=data, backfill=list(extra)
        )

    p = bar_age()
    assert prepare(p)["missing"] == [-60_000]
    result = engine("campaignAssess", strategy=p.wire(), recording=data, backfill=[])
    assert result["outcome"] == "missing_history" and result["simulation"] is None
    assert prepare(p, [dict(earlier, final=False)])["missing"] == [-60_000]
    ready = prepare(p, [earlier])
    assert ready["supplemented"] == [[-60_000, 1]] and ready["missing"] == []
    assert prepare(bar_age(None), [earlier])["missing"] == [60_000]
    assert prepare(bar_age(61_999), [earlier])["missing"] == [60_000]
    mixed = on(quote("X")).choose(
        (width() <= ticks(8)) & (minutes("X").closed(2).range_ticks() <= ticks(8)), full(), full()
    )
    assert prepare(mixed)["missing"] == [-60_000, 60_000]
    assert prepare(mixed, [earlier])["missing"] == [60_000]
    anchor = dict(earlier, at=[60_000] * 3)
    # Accepting a newer close moves both requirements onto [0,60_000].
    assert prepare(mixed, [anchor])["missing"] == []
    with pytest.raises(Failure, match="noncausal_input"):
        prepare(p, [dict(earlier, at=[-60_000, 60_000, 62_001])])
