"""Versioned SDK graph, recorded failure and replay checks."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from pathlib import Path

import pytest
from qmtl import (
    Failure,
    Program,
    Quotes,
    Session,
    bid,
    explain,
    fill,
    full,
    inventory,
    lots,
    minutes,
    on,
    quote,
    read_strategy,
    simulate,
    state,
    ticks,
    timer,
    worker,
)
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.owner import profile
from qmtl_runtime.transport import encode

CASE = json.loads(Path("contracts/fixtures/composition.json").read_text())
DATA, WANT = CASE["input"], CASE["expected"]
MAKER = Quotes("X", 5, 12, 2, 1)


def direct(bars=30, *, confirm=False):
    q = quote("X")
    width = minutes("X").closed(bars).range_ticks()
    ok = (q.ask - q.bid >= ticks(5)) & (width <= ticks(12)) & (inventory("X") + lots(1) <= lots(2))
    yes = full(bid("buy", q.bid, lots(1)))
    if not confirm:
        return on(q).choose(ok, yes, full())
    prev = state("previous", initial=False)
    return on(q).update(prev, ok).choose(prev.value & ok, yes, full())


@pytest.fixture()
def world(tmp_path, kernel_path):
    with Deployment(
        tmp_path / "project", kernel_path, mode="distributed", diagnostics=True
    ) as owner:
        path = tmp_path / "profile.json"
        path.write_bytes(encode(profile(owner.client(), owner.mode)))
        path.chmod(0o600)
        with Session.connect(path) as s:
            yield owner, s.world("paper")


def test_construct_edit_and_round_trip():
    original = MAKER.expand()
    assert original == direct(60)
    short = direct()
    assert short == MAKER.window(30) == original.window(30)
    assert explain(original)["history"] == 60 and explain(short)["history"] == 30
    assert short.wire() == DATA["strategy"]
    for strategy in (
        direct(confirm=True),
        short,
        original,
        short.with_events(fill("X")),
        short.with_events(timer(100)),
    ):
        assert Program.read(strategy.export()) == strategy
    changed = direct(confirm=True).window(45)
    assert changed == direct(45, confirm=True)
    shuffled = deepcopy(DATA["strategy"])
    shuffled["ports"].reverse()
    assert Program.read(encode(shuffled)) == short


def test_truth_closures_cannot_escape_as_host_booleans():
    q = quote("X")
    guard = q.ask - q.bid >= ticks(5)
    with pytest.raises(Failure, match="symbolic_condition") as e:
        bool(guard)
    assert e.value.context["expression"] == "ge@1" and "choose" in e.value.remedy
    with pytest.raises(Failure, match="symbolic_condition"):
        _ = ticks(0) <= q.bid <= ticks(4)
    with pytest.raises(Failure, match="conflicting_write"):
        full(bid("buy", q.bid, lots(1)), bid("buy", q.bid, lots(1)))
    with pytest.raises(Failure, match="type_mismatch"):
        _ = inventory("X") + ticks(1)


@pytest.mark.parametrize("index,want", list(enumerate(WANT["invalid_at"])))
def test_import_preserves_the_first_refusal(index, want):
    program = deepcopy(DATA["strategy"])
    d = program["decision"]
    kind, v = DATA["invalid_at"][index]
    match kind:
        case "guard":
            d["output"][1] = v
        case "output":
            d["output"] = v
        case "update":
            d["updates"] = [v]
        case "double":
            d["updates"] = [v, v]
        case "inactive":
            d["output"][3] = v
    payload = encode(program)
    with pytest.raises(Failure) as err:
        Program.read(payload)
    assert [err.value.code, err.value.context["port"]] == want
    assert payload == encode(program)


def test_version_and_invalid_ports():
    p = deepcopy(DATA["strategy"])
    with pytest.raises(Failure, match="unsupported_schema"):
        Program.read(encode({**p, "ir": 4}))
    with pytest.raises(Failure, match="invalid_input"):
        Program.read(b'{"ir":3,"ir":4}')
    for code, port in [
        ("type_mismatch", ["X.ask", "quote.ask", "lots"]),
        ("invalid_port", ["X.ask", "quote.bid", "ticks"]),
        ("duplicate_port", p["ports"][1]),
    ]:
        with pytest.raises(Failure, match=code):
            Program.read(encode({**p, "ports": [port, *p["ports"][1:]]}))


def test_ir_negotiation_precedes_request_and_persistence(world):
    _, w = world
    w._session._has_composition = False
    with pytest.raises(Failure, match="unsupported_capability") as err:
        w.submit(direct())
    assert err.value.context == {"port": "strategy@3"}
    assert not w.requests()
    assert w.submit(MAKER).summary()["complete"]


def test_graph_identity_and_outputs(world):
    _, w = world
    first = w.submit(MAKER, request_id="same")
    again = w.submit(direct(60), request_id="same", data="day1")
    assert first.receipt == again.receipt
    with pytest.raises(Failure, match="request_conflict"):
        w.submit(direct(), request_id="same")
    short = w.submit(MAKER.window(30))
    assert short.receipt["graph"] != first.receipt["graph"]
    assert short.summary()["intent"] == "bid" and first.summary()["intent"] == "empty"
    assert short.summary()["width_ticks"] == 12 and first.summary()["width_ticks"] == 13
    confirmed = direct(confirm=True)
    required = w.explain(confirmed)
    assert required.details["history"] == 30
    expected = required.submit().result()
    simulation = w.submit(Program.read(confirmed.export()), action=simulate, placement=worker)
    observed = simulation.result()
    assert expected["rows"] == observed["rows"]
    assert expected["hypothetical"] == observed["orders"] and len(observed["orders"]) == 2
    assert expected["orders"] == observed["hypothetical"] == []
    assert "private.previous" in observed["execution"]["stages"][1]["slots"]
    assert observed["snapshot"]["private"] == {"version": 5, "values": {"previous": True}}
    absent = w.submit(confirmed, data="gap")
    assert absent.summary()["missing_end_ms"] == -1740000 and absent.summary()["hypothetical"] == 0
    assert absent.result()["snapshot"]["private"] == {"version": 0, "values": {"previous": False}}


@pytest.mark.parametrize(
    "stage,before", [("propagated", 0), ("first_transition", 1), ("first_record", 3)]
)
def test_restore_across_private_state_and_record_boundaries(world, stage, before):
    owner, w = world
    owner.operate("dag", dict(op="hold_stage", stage=stage))
    confirmed = direct(confirm=True)
    run = w.submit(confirmed, action=simulate)
    partial = run.result()
    assert len(partial["rows"]) == before
    if before:
        assert partial["rows"][0]["private"] == {"version": 1, "values": {"previous": True}}
    owner.stop("dag", crash=True)
    owner.start("dag")
    ref = w.lookup(run.request_id)
    assert ref.result()["rows"] == partial["rows"]
    resumed = ref.resume()
    final = resumed.result()
    assert [row["private"]["version"] for row in final["rows"]] == WANT["versions"]
    assert [row["event"]["seq"] for row in final["rows"] if row["intent"] == "bid"] == [42, 45]
    assert (
        len(final["orders"]) == 2
        and final["orders"][0][1] == "new"
        and final["orders"][1][1] == "cancel"
    )
    assert resumed.resume().result() == final
    owner.operate("world", dict(op="permission", subject="researcher", read=False))
    with pytest.raises(Failure, match="read_revoked"):
        resumed.resume()


def test_bad_snapshot_or_cross_program_restore_is_held(world):
    owner, w = world
    confirmed = direct(confirm=True)
    runs = [w.submit(confirmed, action=simulate) for _ in range(7)]
    other = w.submit(confirmed.window(10), action=simulate)
    owner.stop("dag", crash=True)
    with closing(sqlite3.connect(owner.data / "dag/state.sqlite")) as db, db:

        def get(run):
            return json.loads(
                db.execute("select finalized from paper_jobs where run=?", (run.run,)).fetchone()[0]
            )

        for idx, run in enumerate(runs):
            final = get(run)
            if idx == 0:
                final["state"]["private"]["values"]["previous"] = False
            if idx == 1:
                final["state"]["schema"] = 2
            if idx == 2:
                final = get(other)
            if idx == 3:
                final["state"]["private"]["version"] += 1
            db.execute(
                "update paper_jobs set finalized=? where run=?",
                ({4: b"", 5: None, 6: "not bytes"}.get(idx, encode(final)), run.run),
            )
    owner.start("dag")
    for run in runs:
        for handle in [w.lookup(run.request_id), run.resume()]:
            assert (
                handle.summary()["state"] == "recovery_required"
                and not handle.summary()["complete"]
            )
            assert handle.result()["orders"] == []
    assert other.summary()["complete"] and other.status()["complete"]


def test_templates_survive_export_without_unknown_field_loss():
    from qmtl import Cross, Target

    for item in [Target("X", 7, 1), MAKER, Cross("X", "Y", 3, 1, 100), direct(confirm=True)]:
        assert read_strategy(item.export()) == item
        enriched = {**item.wire(), "future": True}
        raw = encode(enriched)
        with pytest.raises(Failure):
            read_strategy(raw)
        assert raw == encode(enriched)


@pytest.mark.parametrize("bad", ["nodes", "updates", "initial", "timer", "version"])
def test_import_limits_and_type_confusion(bad):
    program = direct(confirm=True).wire()
    d = program["decision"]
    match bad:
        case "nodes":
            arg = ["bool", True]
            for _ in range(12):
                arg = ["and@1", arg, arg]
            d["output"][1] = arg
        case "updates":
            d["updates"] = [[f"cell{n}", False, ["bool", True]] for n in range(33)]
        case "initial":
            d["updates"][0][1] = 1
        case "timer":
            d["ttl_ms"] = 1
        case "version":
            program["ir"] = True
    with pytest.raises(Failure):
        read_strategy(encode(program))
