"""Cross the same public boundaries as a writer editing somebody else's strategy."""

from copy import deepcopy
from dataclasses import replace

import pytest
from qmtl import (
    Failure,
    Field,
    Program,
    Recording,
    Session,
    campaign,
    choose,
    closed_bar,
    explain,
    lots,
    on_either,
    partial_bid,
    quote,
    read_strategy,
    simulate,
    ticks,
    unchanged,
    worker,
)
from qmtl.authoring import draft
from qmtl_runtime.authoring import prepare
from qmtl_runtime.catalog import EXAMPLES
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.owner import profile
from qmtl_runtime.permissions import INITIAL
from qmtl_runtime.recording import parse
from qmtl_runtime.transport import decode, encode

from examples.python.event_rules import edit, goal, pair, stricter
from examples.python.operations import half_edge
from scripts.event_cases import (
    CHANGES,
    FORMS,
    INPUT,
    WANT,
    commands,
    invalid,
    nested,
    observations,
    original,
    review_tape,
    tape,
    target_order,
    verify,
)
from scripts.strategy_cases import check_standing, main_case, signal_case, standing_case
from scripts.world_planning import Context


@pytest.fixture(scope="module")
def engine(kernel_path):
    with Kernel(kernel_path) as service:
        yield service


@pytest.fixture
def world(tmp_path, kernel_path):
    with Deployment(
        tmp_path / "project", kernel_path, mode="distributed", diagnostics=True
    ) as owner:
        path = tmp_path / "profile.json"
        path.write_bytes(encode(profile(owner.client(), owner.mode)))
        path.chmod(0o600)
        with Session.connect(path) as s:
            yield owner, s.world("paper")


def strategy(name):
    return read_strategy(encode(original(name)))


def replay(engine, rule, data):
    def run(mode):
        return engine("strategyReplay", strategy=rule.wire(), recording=data, evaluation=mode)

    ref = run("reference")
    assert run("incremental") == ref
    return ref["rows"]


def plan(engine, rule):
    return engine("strategyPlan", strategy=rule.wire())["logical"]


@pytest.mark.parametrize("name", WANT["canonical"])
def test_expand_round_trip_and_edit(engine, name):
    template = strategy(name)
    assert template.wire() == original(name)
    v2 = template.wire()
    v2["version"] = v2.pop("ir")
    v2["ports"].reverse()
    v2["triggers"].reverse()
    assert read_strategy(encode(v2)) == template
    assert plan(engine, template)["decision"]["op"] == WANT["canonical"][name]
    if name in FORMS:
        expanded = template.expand()
        assert expanded == (goal() if name == "A" else pair())
        assert expanded.wire() == FORMS[name]
        assert expanded == Program.read(expanded.export()) == expanded.expand()
        assert plan(engine, expanded) == plan(engine, template)
        assert replay(engine, expanded, tape(name)) == replay(engine, template, tape(name))
        assert edit(expanded) == edit(template)
        assert explain(expanded)["history"] == WANT["history"][name]
    else:
        assert template.operation.wire() == original(name)["decision"]["filter"]
        assert edit(template).operation.ticks.wire() == INPUT["filter"]["edit"]
    assert explain(template)["history"] == WANT["history"][name]
    revised = edit(template)
    assert revised == read_strategy(revised.export()) and template.wire() == original(name)
    assert plan(engine, revised) != plan(engine, template)
    for item, changed in ((template, False), (revised, True)):
        verify(name, replay(engine, item, tape(name)), edited=changed)


@pytest.mark.parametrize("name", ["A", "M", "B1", "registered"])
def test_only_checked_expansions_shrink_on_the_execution_hop(engine, name):
    template = strategy(name)
    data = Recording(main_case() if name == "B1" else tape(name))

    def check(rule, expected):
        request = draft(rule, data=data, action=simulate)
        original_bytes = encode(request)
        prepared = prepare(Context(), "ann", INITIAL, engine, EXAMPLES, request, None)
        assert encode(request) == original_bytes and request["strategy"] == rule.wire()
        sent = decode(prepared.dag)
        assert read_strategy(encode(sent["strategy"])) == expected
        if rule != expected:
            assert sent["strategy"] == prepared.inspection["plan"]["strategy"]
            assert len(encode(sent["strategy"])) < len(rule.export())
        else:
            assert sent["strategy"] == rule.wire()
        assert parse(sent, engine).plan() == prepared.inspection["plan"]
        return prepared

    base = check(template, template)
    if name != "registered":
        expanded = template.expand()
        checked = check(expanded, template)
        assert checked.identity == base.identity and checked.inspection == base.inspection
        independent = expanded.wire()
        independent["ports"].clear()
        assert expanded.wire()["ports"]
    revised = template.window(30) if name == "B1" else edit(template)
    assert check(revised, revised).identity != base.identity


def test_final_revision_and_reconciliation(engine):
    rule = strategy("A")
    threshold = replace(rule, threshold=CHANGES["threshold"])
    assert threshold.expand() == stricter(rule)
    assert plan(engine, threshold) == plan(engine, threshold.expand())
    assert observations(replay(engine, threshold.expand(), tape("A"))) == WANT["A"]["threshold"]
    for item in (rule, rule.expand(), edit(rule)):
        rows = replay(engine, item, target_order())
        assert commands(rows) == WANT["A"]["commands"]
        assert rows[-1]["reserved"] == WANT["A"]["held_after_cancel"]
        assert rows[-1]["working"] == rows[-2]["working"] and not rows[0]["judged"]


def test_both_triggers_preserve_arrival_order_and_deadlines(engine):
    rule = strategy("M")
    assert stricter(rule) == replace(rule, minimum=CHANGES["minimum"]).expand()
    x, y = quote("X"), quote("Y")
    limited = rule.expand().with_condition(x.ask >= y.bid)
    assert {n for n, *_ in limited.wire()["ports"]} == {"X.bid", "X.ask", "Y.bid"}
    assert read_strategy(limited.export()) == limited
    with pytest.raises(Failure, match="unsupported_alignment"):
        limited.with_condition(x.ask >= x.bid)
    with pytest.raises(Failure, match="type_mismatch"):
        limited.with_condition(ticks(1))
    for variant, key in (("minimum", "minimum"), ("ttl_ms", "short")):
        other = replace(rule, **{variant: CHANGES[variant]})
        assert plan(engine, other) == plan(engine, other.expand())
        for p in (other.expand(), other.expand().offset_bids(ticks(0))):
            assert observations(replay(engine, p, tape("M"))) == WANT["M"][key]
    for item in (rule.expand(), edit(rule)):
        assert observations(replay(engine, item, tape("M", reverse=True))) == WANT["M"]["reverse"]
        rec = tape("M")
        # Same receipt time as before, application delayed to the peer's exact deadline.
        for row in rec["events"][2:4]:
            row["at"][2] = rule.ttl_ms
        rows = replay(engine, item, rec)
        assert observations(rows) == WANT["M"]["short"] and not commands(rows)
        assert rows[2]["blocked"] == "alignment"


@pytest.mark.parametrize("confined", [False, True])
def test_primary_slot_and_standing_owner(engine, confined):
    for item in (pair(), pair().offset_bids(ticks(0))):
        check_standing(replay(engine, item, standing_case(confined)), confined)


@pytest.mark.parametrize("index,sources", list(enumerate(INPUT["quote_sources"])))
def test_operand_order_survives_repeated_and_reversed_sources(engine, index, sources):
    fields = [Field(s.split(".")[1]) for s in sources]
    for name in ("B1", "M", "registered"):
        rule = replace(strategy(name), lhs=fields[0], rhs=fields[1])
        assert rule == read_strategy(rule.export())
        if name == "registered":
            assert (
                replay(engine, rule, signal_case(0))[-1]["edge"]
                == WANT["registered"]["source_edge"][index]
            )
        else:
            assert plan(engine, rule) == plan(engine, rule.expand())


def test_signed_intermediates_are_checked_before_outer_subtraction(engine):
    rule = strategy("registered")
    edges = [replay(engine, rule, signal_case(x))[-1]["edge"] for x in INPUT["signal_extremes"]]
    assert edges == WANT["registered"]["boundary_edge"]
    raw = rule.wire()
    raw["decision"]["filter"]["ticks"] = nested(INPUT["max_depth"])
    assert plan(engine, read_strategy(encode(raw)))["decision"] == raw["decision"]
    raw["decision"]["filter"]["ticks"] = INPUT["overflow"]
    with pytest.raises(Failure, match=WANT["registered"]["overflow"]):
        replay(engine, read_strategy(encode(raw)), signal_case(1))


@pytest.mark.parametrize("reason,code,port", WANT["invalid"])
def test_untrusted_declarations_fail_locally_and_in_the_kernel(engine, reason, code, port):
    raw = invalid(reason)
    original_payload = encode(raw)
    with pytest.raises(Failure) as exc:
        read_strategy(original_payload)
    assert [exc.value.code, exc.value.context["port"]] == [code, port]
    assert original_payload == encode(raw)
    if reason in ("unknown_atom", "deep"):
        with pytest.raises(Failure, match=code):
            engine("strategyPlan", strategy=raw)
    else:
        assert engine("strategyPlan", strategy=raw) == {"rejected": code, "port": port}


@pytest.mark.parametrize("name", WANT["canonical"])
def test_unrecognized_fields_and_aliases_are_never_discarded(engine, name):
    v2 = original(name)
    for value in (v2, edit(strategy(name)).wire()):
        malformed = deepcopy(value)
        malformed["decision"]["effect"] = "other"
        duplicate = dict(value, version=value["ir"])
        map_keys = dict(value, triggers=dict.fromkeys(value["triggers"], True))
        for raw in (malformed, duplicate, map_keys):
            with pytest.raises(Failure):
                read_strategy(encode(raw))
            with pytest.raises(Failure):
                engine("strategyPlan", strategy=raw)


def test_ill_typed_or_inactive_sizes_and_foreign_state_rejected(engine):
    bar = closed_bar("X")
    with pytest.raises(Failure, match="invalid_size"):
        bar.target(choose(bar.close >= ticks(1), lots(2), lots(-1)))
    with pytest.raises(Failure, match="invalid_size"):
        partial_bid("buy", ticks(0), choose(bar.close >= ticks(0), lots(1), lots(0)))
    with pytest.raises(Failure, match="invalid_port"):
        bar.target(choose(quote("X").bid >= ticks(1), lots(1), lots(0)))
    with pytest.raises(Failure, match="unsupported_alignment"):
        on_either(quote("X"), quote("Y"), ttl_ms=1).choose(
            quote("X").bid >= ticks(1), unchanged(), unchanged()
        )
    for n, code in ((lots(-1) + lots(-1), "invalid_size"), (lots(2**63 - 1) + lots(1), "overflow")):
        value = goal().with_target_fallback(n)
        assert observations(replay(engine, value, target_order_before_correction()))[-2:] == [
            8,
            "duplicate",
        ]
        with pytest.raises(Failure, match=code):
            replay(engine, value, tape("A"))


def target_order_before_correction():
    data = target_order()
    data["events"].pop()
    return data


def test_event_negotiation_precedes_receipt(world):
    _, w = world
    w._session._has_events = False
    for rule, name in ((goal(), "A"), (pair(), "M")):
        with pytest.raises(Failure, match="unsupported_capability") as err:
            w.submit(rule, data=Recording(tape(name)))
        assert err.value.context == {"port": WANT["features"][1]}
    assert not w.requests()
    assert w.submit(strategy("M"), data=Recording(tape("M"))).summary()["complete"]


@pytest.mark.parametrize("name", WANT["canonical"])
def test_world_identity_review_and_resume(world, name):
    owner, w = world
    template = strategy(name)
    data = Recording(tape(name))
    base = w.submit(template, data=data, request_id="same")
    if name in FORMS:
        retried = w.submit(template.expand(), data=data, request_id="same")
        assert retried.receipt == base.receipt
    change = edit(template)
    with pytest.raises(Failure, match="request_conflict"):
        w.submit(change, data=data, request_id="same")
    altered = w.submit(change, data=data)
    assert altered.receipt["graph"] != base.receipt["graph"]
    for run, revised in ((base, False), (altered, True)):
        verify(name, run.result()["rows"], edited=revised)
    if name == "A":
        for item in (template, template.expand(), change):
            with pytest.raises(Failure) as exc:
                w.explain(item, data=data, action=campaign("joint", "goal"))
            assert [exc.value.code, exc.value.context["port"]] == WANT["A"]["review"]
    if name == "M":
        for item in (template, template.expand(), change):
            action = campaign("joint", "pair")
            expired = w.submit(item, data=data, action=action).result()
            assert expired["state"] == WANT["M"]["expired_review"]
            assert not expired["orders"]
            details = w.explain(item, data=Recording(review_tape()), action=action)
            assert "partial_quotes" in [p["capability"] for p in details.details["review"]]
            candidate = details.submit().result()
            assert candidate["state"] == WANT["M"]["review"]
            assert not candidate["orders"]
    owner.operate(
        "dag", dict(op="hold_stage", stage="first_judgment" if name == "A" else "first_record")
    )
    trial = w.submit(change, data=data, action=simulate, placement=worker)
    cut = trial.result()
    assert not cut["complete"] and len(cut["rows"]) == INPUT["stop_after"][name]
    owner.stop("dag", crash=True)
    owner.start("dag")
    recovered = w.lookup(trial.request_id)
    assert recovered.receipt == trial.receipt and recovered.result()["rows"] == cut["rows"]
    result = recovered.resume().result()
    assert recovered.resume().result() == result and result["complete"]
    assert result["orders"] == altered.result()["hypothetical"]
    assert result["rows"] == altered.result()["rows"] and not result["trading"]


def test_event_consumers_bind_pending_operations_to_their_specific_slot(world):
    import json
    import sqlite3
    from contextlib import closing

    owner, w = world
    bar = closed_bar("X")
    goal_half = bar.target(choose(half_edge(bar.close) >= ticks(4), lots(8), lots(0)))
    x, y = quote("X"), quote("Y")
    gap = (x.ask - x.bid) - (y.ask - y.bid)
    market_half = on_either(x, y, ttl_ms=100).choose(
        half_edge(gap) >= ticks(1), partial_bid("buy", x.bid, lots(1)), unchanged()
    )
    runs = []
    owner.operate("dag", dict(op="hold_stage", stage="first_call"))
    for name, rule in (("A", goal_half), ("M", market_half)):
        run = w.submit(rule, data=Recording(tape(name)), action=simulate)
        assert len(run.result()["trace"]["pending"]) == 1
        runs.append(run)
    owner.stop("dag", crash=True)
    with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db:
        waiting = [
            json.loads(
                db.execute(
                    "select waiting from paper_invocations where run=?", (r.run,)
                ).fetchone()[0]
            )[0]
            for r in runs
        ]
    assert [request["scope"] for request in waiting] == WANT["unary_scopes"]
    owner.start("dag")
    for run, expected in zip(runs, ([4, 4, 5], [0, 1, 0]), strict=True):
        answer = run.resume().result()
        assert answer["complete"] and answer == run.resume().result()
        assert [
            call["result"] for row in answer["rows"] for call in row.get("calls", [])
        ] == expected
