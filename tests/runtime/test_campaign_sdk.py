"""The SDK exposes reviewed paper recordings without an author-side approval type."""

import asyncio
from copy import deepcopy
from dataclasses import replace

import pytest
from qmtl import (
    AsyncSession,
    Backfill,
    Campaign,
    Execution,
    Failure,
    Load,
    Placement,
    Quotes,
    Recording,
    Recovery,
    Session,
    Target,
)
from scripts.lifecycle_cases import SCENARIO
from qmtl.session import _validated_run
from qmtl_runtime.transport import encode
from scripts.campaign_cases import body


def campaign(slot="A", past=False):
    fixture = body(slot, past=past)
    return Campaign(
        Quotes("X", 5, 12, 2, 1, ttl_ms=100),
        Recording(fixture["recording"]),
        fixture["account"],
        slot,
        Backfill.read(encode(fixture["backfill"])),
        execution=Execution.REPLAY if past else Execution.PAPER,
    )


def test_author_declarations_are_closed_and_bound():
    first = campaign()
    assert first.wire() == body()
    assert campaign("C", True).wire() == body("C", past=True)
    wire = first.wire()
    wire["backfill"].clear()
    assert first.wire() == body()
    assert (
        replace(first, load=Load(50, 3, Recovery.HOST, 5000), placement=Placement.WORKER).wire()[
            "latency"
        ]
        == "required"
    )
    for args in [
        dict(slot="common"),
        dict(slot="unassigned"),
        dict(slot=""),
        dict(strategy=Target("X", 1, 1)),
        dict(account=False),
        dict(execution="live"),
    ]:
        with pytest.raises(Failure):
            replace(first, **args)
    for value in [0, False, -1]:
        with pytest.raises(Failure):
            Load(budget_us=value)
    for value in [b"[1]", b'[{"at":0}]', b"{}", b"null"]:
        with pytest.raises(Failure):
            Backfill.read(value)


def test_campaign_run_lookup_and_corrupt_response(tmp_path, kernel_path, monkeypatch):
    monkeypatch.setenv("QMTL_KERNEL", str(kernel_path))
    with Session.local(tmp_path / "project") as session:
        run = session.submit_campaign(campaign(), request_id="candidate1")
        progress = run["progress"]
        assert progress["state"] == "candidate" and not progress["allowed"]
        assert session.trace("candidate1")["receipt"] == run["receipt"]
        assert session.lookup(run=run["receipt"]["run"])["progress"] == progress
        for path, value in [
            (("decision", "active"), 1),
            (("decision", "revision"), 0),
            (("binding", "account"), "wrong"),
            (("binding", "graph"), "other"),
            (("decision", "trade"), True),
            (("allowed",), True),
            *((("lifecycle", key), value) for key, value in SCENARIO["edits"]),
            (("lifecycle", "simulation", "assumed_fills"), True),
            (("lifecycle", "nomination", "selected"), 1),
            (("lifecycle",), None),
            (("decision", "target_version"), 9),
            (("history", "missing"), {}),
            (("simulation", "orders"), "x"),
        ]:
            bad = deepcopy(run)
            item = bad["progress"]
            for key in path[:-1]:
                item = item[key]
            item[path[-1]] = value
            with pytest.raises(Failure, match="invalid_response"):
                _validated_run(
                    bad,
                    dict(op="submit", request_id="candidate1", world="paper", dag=campaign().wire()),
                    run["receipt"]["project"],
                )

        async def observe():
            other = AsyncSession(session)
            held = await other.submit_campaign(campaign("C", True), request_id="historyC")
            assert held["progress"]["state"] == "replay_only"
            assert (await other.resume("historyC"))["progress"] == held["progress"]

        asyncio.run(observe())
