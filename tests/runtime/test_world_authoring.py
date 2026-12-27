"""Independent world fixtures through the public SDK and the actual three services."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from qmtl import (
    AsyncSession,
    Campaign,
    DataRef,
    Failure,
    Quotes,
    Recording,
    Session,
    Trial,
    auto,
    campaign,
    evaluate,
    explain,
    simulate,
    worker,
)
from qmtl.authoring import draft
from qmtl_runtime.catalog import EXAMPLES, Catalog, example, read_catalog
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.owner import profile
from qmtl_runtime.transport import encode

from scripts.strategy_cases import FIXTURES, main_case

VECTORS = json.loads((FIXTURES / "world_submission.json").read_bytes())
DATA, WANT = VECTORS["input"], VECTORS["expected"]
MAKER = Quotes("X", 5, 12, 2, 1)
TAPE = Recording(example(gap=False))


def manifest(rows):
    return [dict(zip(DATA["columns"], row), recording=example(gap=row[0] == "gap")) for row in rows]


def private(path: Path, payload):
    path.write_bytes(encode(payload))
    path.chmod(0o600)
    return path


@pytest.fixture()
def remote(tmp_path, kernel_path):
    with Deployment(
        tmp_path / "services", kernel_path, mode="distributed", diagnostics=True
    ) as owner:
        path = private(tmp_path / "profile.json", profile(owner.client(), owner.mode))
        yield owner, path


def test_named_cases():
    cases = manifest(DATA["catalog"])
    results = []
    for subject, label in DATA["resolve"]:
        catalog = Catalog.for_reader(cases, subject)
        try:
            results.append([str(catalog.select(label).ref)])
        except Failure as error:
            results.append([error.code, *error.context.get("candidates", [])])
    assert results == WANT["resolve"]


def test_explicit_catalog_replaces_examples_and_fails_closed(tmp_path):
    path = tmp_path / "recordings.json"
    assert read_catalog(tmp_path, "ann") == EXAMPLES
    for rows in [[], manifest(DATA["catalog"])]:
        private(path, dict(schema=1, entries=rows))
        assert read_catalog(tmp_path, "ann") == Catalog.for_reader(rows, "ann")
    path.chmod(0o644)
    with pytest.raises(Failure, match="invalid_configuration"):
        read_catalog(tmp_path, "ann")
    path.unlink()
    path.symlink_to(tmp_path / "absent")
    with pytest.raises(Failure, match="invalid_configuration"):
        read_catalog(tmp_path, "ann")


@pytest.mark.parametrize("data", ["", "day1@0", "day1@07", "day1@@7", "wrong/name", 1, True, {}])
def test_reject_malformed_sources(data):
    with pytest.raises(Failure):
        draft(MAKER, data=data)


def test_offline_declaration_and_legacy_defaults():
    assert explain(MAKER) == dict(
        strategy=MAKER.wire(),
        history=60,
        required_features=[["strategy@2", "/ir"]],
        triggers=["quote"],
        world=None,
        build=None,
        placement=None,
        trade=False,
    )
    assert draft(MAKER) == draft(MAKER, action=evaluate, placement=auto)
    assert draft(MAKER, data=DataRef("day1", 7)) == draft(MAKER, data="day1@7")
    for old in [Trial(MAKER, TAPE), Campaign(MAKER, TAPE, "demo", "A")]:
        wire = old.wire()
        wire["source"] = wire.pop("recording")
        assert draft(old) == wire
        for extra in [dict(action=evaluate), dict(placement=worker), dict(data="day1")]:
            with pytest.raises(Failure, match="conflicting_options"):
                draft(old, **extra)


def assert_first(run):
    summary = run.summary()
    assert {k: summary[k] for k in WANT["first"]} == WANT["first"]
    assert summary["input_ready"] and summary["next"] and summary["complete"]


def test_first_and_gap(tmp_path, kernel_path):
    with Session.local(tmp_path) as session:
        world = session.world("paper")
        request = world.request(MAKER, data="day1")
        plan = request.explain()
        assert plan.details["inputs"] == {"history": 60, "interval_ms": [0, 50], "rows": 6}
        assert plan.details["trade"] is False and plan.details["history"] == 60
        assert world.requests() == ()
        with pytest.raises(Failure, match="not_found"):
            world.lookup(request.request_id)
        run = plan.submit()
        assert_first(run.wait())
        assert world.requests() == (request.request_id,)
        assert run.trace()["rows"][0]["intent"] == "empty"
        assert run.result()["orders"] == []
        assert (
            world.submit(
                MAKER,
                request_id=run.request_id,
                data=DataRef("day1", 7),
                action=evaluate,
                placement=auto,
            ).receipt
            == run.receipt
        )
        for changed in [
            dict(data="day1@8"),
            dict(data="gap"),
            dict(data=TAPE),
            dict(placement="local"),
            dict(action=simulate),
        ]:
            with pytest.raises(Failure, match="request_conflict"):
                world.submit(MAKER, request_id=run.request_id, **changed)
        gap = world.submit(MAKER, data="gap").wait().summary()
        assert {k: gap[k] for k in WANT["gap"]} == WANT["gap"]
        assert gap["hold_row"] == 1 and not gap["input_ready"] and gap["hold"] == "closed.minute"
        assert world.submit(MAKER, data=TAPE).receipt["plan"] == run.receipt["plan"]
        assert world.submit(Trial(MAKER, TAPE)).summary()["action"] == "simulate"
        assert (
            world.submit(MAKER, action=campaign("demo", "A")).wait().summary()["state"]
            == "candidate"
        )
        for kwargs, code in [
            (dict(data="other"), "missing_data"),
            (dict(require_latency=True), "unqualified"),
            (dict(artifact="absent"), "artifact_mismatch"),
        ]:
            with pytest.raises(Failure, match=code):
                world.submit(MAKER, **kwargs)
        with pytest.raises(Failure, match="wrong_scope"):
            run.withdraw()
        with pytest.raises(Failure, match="unknown_world"):
            session.world("live")
    with Session.local(tmp_path) as reopened:
        fresh = reopened.world("paper")
        assert request.request_id in fresh.requests()
        assert fresh.lookup(request.request_id).receipt == run.receipt
    with pytest.raises(Failure, match="session_closed"):
        run.result()


def permission(owner, enabled):
    return owner.operate("world", dict(op="permission", read=enabled, subject="researcher"))


def test_explain_recheck_and_retries(remote):
    owner, path = remote
    catalog = owner.data / "gateway" / "recordings.json"

    def bind(rows):
        private(catalog, dict(schema=1, entries=rows))

    def rows(revision):
        return manifest([["day1", revision, ["researcher"], True]])

    with Session.connect(path) as s:
        world = s.world("paper")
        bind(rows(7))
        first = world.submit(MAKER, request_id="one")
        for i, change in enumerate(["content", "revision", "missing", "read_version", "revoked"]):
            bind(rows(7))
            req = world.request(MAKER, data="day1", request_id=f"new{i}")
            plan = req.explain()
            if change == "content":
                modified = rows(7)
                modified[0]["recording"]["events"].pop()
                bind(modified)
            elif change == "revision":
                bind(rows(8))
            elif change == "missing":
                bind([])
            else:
                permission(owner, False)
                if change == "read_version":
                    permission(owner, True)
            with pytest.raises(
                Failure, match="read_revoked" if change == "revoked" else "recheck_required"
            ):
                plan.submit()
            permission(owner, True)
            with pytest.raises(Failure, match="not_found"):
                world.lookup(req.request_id)
        bind(rows(7) + rows(8))
        with pytest.raises(Failure, match="ambiguous_data") as error:
            world.submit(MAKER, data="day1")
        assert error.value.context == {"candidates": ["day1@7", "day1@8"]}
        assert world.submit(MAKER, request_id="one", data="day1").receipt == first.receipt
        bind(rows(8))
        with pytest.raises(Failure, match="read_revoked"):
            first.status()
        bind(rows(7))
        permission(owner, False)
        for read in [
            world.requests,
            first.wait,
            first.status,
            first.result,
            first.trace,
            first.resume,
            lambda: world.lookup("one"),
        ]:
            with pytest.raises(Failure, match="read_revoked"):
                read()


def test_no_write_without_private_ref_and_recovery_after_loss(remote):
    owner, path = remote
    with Session.connect(path) as s:
        w = s.world("paper")
        prepared = w.explain(MAKER)
        folder = path.parent / f".qmtl-requests-{prepared.details['scope']}"
        folder.mkdir(mode=0o755)
        folder.chmod(0o755)
        for ident, code in [(None, "request_id_required"), ("fixed", "reference_unavailable")]:
            req = w.request(MAKER, request_id=ident)
            with pytest.raises(Failure, match=code):
                req.submit()
            with pytest.raises(Failure, match="not_found"):
                w.lookup(req.request_id)
        folder.chmod(0o700)
        for ident in [None, "lost"]:
            req = w.request(MAKER, request_id=ident)
            owner.operate(
                "gateway",
                dict(
                    op="lose_response",
                    request_id=req.request_id,
                    fault=dict(operation="submit", missing=1),
                ),
            )
            with pytest.raises(Failure, match="outcome_unknown") as error:
                req.submit()
            assert error.value.context == {"request_id": req.request_id}
            assert owner.operate("gateway", dict(op="lose_response", fault="finish")) == {
                "matches": 1
            }
            assert req.request_id in w.requests()
            recovered = w.lookup(req.request_id)
            assert_first(recovered)
            assert req.submit().receipt == recovered.receipt
            assert w.request(MAKER).request_id != req.request_id
        for file in folder.glob("*.qref"):
            assert not file.stat().st_mode & 0o077
            assert owner.client().token.encode() not in file.read_bytes()
            assert b"gateway" not in file.read_bytes()
        file.write_bytes(file.read_bytes()[:-1])
        with pytest.raises(Failure, match="recovery_required"):
            w.requests()


def test_wait_cancellation_and_duplicate_never_restart(remote):
    owner, path = remote

    async def exercise():
        async with await AsyncSession.connect(path) as s:
            w = s.world("paper")
            owner.operate("gateway", dict(op="hold_stage", stage="accepted"))
            run = await w.submit(MAKER, data="day1", action=simulate, placement=worker)
            owner.operate("gateway", dict(op="hold_stage", stage=None))
            assert (await run.wait(timeout=0, stage="accepted")).summary()["state"] == "accepted"
            with pytest.raises(Failure, match="timeout") as error:
                await run.wait(timeout=0)
            assert error.value.context == {"run": run.run, "request_id": run.request_id}
            waiter = asyncio.create_task(run.wait(timeout=10))
            await asyncio.sleep(0)
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiter
            duplicate = await w.submit(
                MAKER, request_id=run.request_id, action=simulate, placement=worker
            )
            assert (
                duplicate.receipt == run.receipt
                and (await duplicate.status())["state"] == "accepted"
            )
            assert (await run.result())["state"] == (await run.trace())["state"] == "accepted"
            assert await w.requests() == (run.request_id,)
            resumed = await run.resume()
            assert (await resumed.wait()).summary()["complete"]
            stopped = await run.withdraw()
            assert (
                stopped.receipt["plan"]["target"] == run.run
                and stopped.request_id != run.request_id
            )
            assert not (await run.result())["allowed"]

    asyncio.run(exercise())


def test_partial_fill_does_not_disappear_on_withdrawal(remote):
    owner, path = remote
    with Session.connect(path) as session:
        world = session.world("paper")
        owner.operate("dag", dict(op="hold_stage", stage="first_record"))
        request = world.request(
            Quotes("X", 5, 12, 2, 1, ttl_ms=100),
            data=Recording(main_case()),
            action=simulate,
            request_id="held",
        )
        run = request.submit()
        owner.operate("dag", dict(op="hold_stage", stage=None))
        prefix = run.result()
        assert prefix["orders"] and not prefix["complete"]
        assert request.submit().result() == prefix
        stopped = run.withdraw()
        assert stopped.result()["snapshot"]["reserved"] == 1
        assert run.resume().summary()["state"] == "withdrawn"
        assert run.result()["orders"] == prefix["orders"]


def test_missing_manifest_cannot_lend_demo_rights(remote):
    owner, path = remote
    catalog = owner.data / "gateway" / "recordings.json"
    private(catalog, dict(schema=1, entries=manifest([["day1", 7, ["researcher"], True]])))
    with Session.connect(path) as s:
        world = s.world("paper")
        original = world.submit(MAKER)
        prospective = world.explain(MAKER)
        catalog.unlink()
        with pytest.raises(Failure, match="read_revoked"):
            original.trace()
        with pytest.raises(Failure, match="recheck_required"):
            prospective.submit()


def test_default_retry_cannot_name_another_input(remote):
    _, path = remote
    with Session.connect(path) as s:
        world = s.world("paper")
        original = world.submit(MAKER, data="gap")
        with pytest.raises(Failure, match="request_conflict"):
            world.submit(MAKER, request_id=original.request_id)


def test_handoff_includes_readers_and_rejects_stale_input(tmp_path, kernel_path):
    from qmtl_runtime.snapshots import backup, relocate

    root = tmp_path / "original"
    with Session.local(root) as s:
        catalog = root / "gateway" / "recordings.json"
        visible = manifest([["book", 3, ["researcher"], True]])
        private(catalog, dict(schema=1, entries=visible))
        run = s.world("paper").submit(MAKER, data="book")
    first = tmp_path / "snapshot"
    backup(root, first)
    private(catalog, dict(schema=1, entries=[]))
    current = tmp_path / "current"
    with pytest.raises(Failure, match="stale_snapshot"):
        relocate(root, first, current)
    private(catalog, dict(schema=1, entries=visible))
    relocate(root, first, current)
    with Session.local(current) as s:
        world = s.world("paper")
        assert world.lookup(run.request_id).receipt == run.receipt
        assert world.submit(MAKER).summary()["data"] == "book@3"


def test_plan_proof_covers_owner_grant_build_and_materialized_input(kernel_path):
    from dataclasses import replace

    from qmtl_runtime.authoring import prepare
    from qmtl_runtime.kernel import Kernel
    from qmtl_runtime.permissions import INITIAL, Access

    from scripts.world_planning import Context

    original = Context()
    base = manifest([["day1", 7, ["ann"], True]])
    changed = manifest([["day1", 7, ["ann"], True]])
    changed[0]["recording"]["events"].pop()
    newer = manifest([["day1", 8, ["ann"], True]])
    with Kernel(kernel_path) as k:

        def planned(context=original, access=INITIAL, entries=base):
            return prepare(
                context, "ann", access, k, Catalog.for_reader(entries, "ann"), draft(MAKER), None
            )

        proof = planned().inspection["confirmation"]
        results = []
        for view in [
            planned(),
            planned(access=Access(True, 3)),
            planned(replace(original, artifact="K2")),
            planned(entries=newer),
            planned(entries=changed),
            planned(replace(original, custody="new")),
        ]:
            try:
                view.verify(proof)
                results.append("accepted")
            except Failure as e:
                results.append(e.code)
        assert results == WANT["confirmed"][:-1]


def test_cannot_overwrite_or_reuse_a_mismatched_private_request(remote):
    owner, path = remote
    with Session.connect(path) as s:
        world = s.world("paper")
        req = world.request(MAKER, data="day1", request_id="before")
        plan = req.explain()
        folder = path.parent / f".qmtl-requests-{plan.details['scope']}"
        folder.mkdir(mode=0o700)
        target = folder / (b"before".hex() + ".qref")
        target.symlink_to(path)
        before = path.read_bytes()
        with pytest.raises(Failure, match="reference_unavailable"):
            plan.submit()
        assert path.read_bytes() == before
        with pytest.raises(Failure, match="not_found"):
            world.lookup("before")
        target.unlink()
        result = plan.submit()
        row = json.loads(target.read_bytes().partition(b"\n")[2])
        assert row["binding"] == result.receipt["binding"]
        assert row["plan"] == result.receipt["plan"]
        assert row["dag"]["source"] == "day1" and row["binding"]["data"] == "day1@7"
        assert row["build"] == owner.build and row["read_version"] == 1
        assert req.submit().receipt == result.receipt


def test_checked_input_cannot_be_replaced_by_a_different_valid_plan(remote):
    from qmtl.world import _check, _run

    _, path = remote
    with Session.connect(path) as s:
        world = s.world("paper")
        plan = world.explain(MAKER, data="day1")
        run = plan.submit()
        for proposal in [
            draft(MAKER, data="gap"),
            draft(MAKER, placement=worker),
            draft(Quotes("X", 5, 13, 2, 1)),
            draft(MAKER, data=Recording(example(gap=True))),
        ]:
            with pytest.raises(Failure, match="invalid_response"):
                _check(plan.details, s.project, proposal)
        reply = s.lookup(run.request_id)
        reply["receipt"]["accepted"] = 1
        assert reply["receipt"] == run.receipt  # Python treats the integer as True.
        with pytest.raises(Failure, match="invalid_response"):
            _run(world, reply, expected=run._accepted)
        for field, value in [
            ("live", True),
            ("measured_pnl", 1),
            ("commands", 1),
            ("rows", 7),
            ("request_id", "other"),
        ]:
            reply = s.lookup(run.request_id)
            reply["summary"][field] = value
            with pytest.raises(Failure, match="invalid_response"):
                _run(world, reply, expected=run._accepted)


def test_new_history_constraints_and_simulated_effects(remote):
    from qmtl import Backfill

    _, path = remote
    with Session.connect(path) as s:
        world = s.world("paper")
        bad = Backfill([dict(at=[1, 2, 3], revision=1, final=True, hlc=[1, 9, 2])])
        with pytest.raises(Failure):
            world.explain(MAKER, action=campaign("demo", "A", backfill=bad))
        assert not world.requests()
        missing = world.submit(MAKER, data="gap", action=campaign("demo", "A")).wait().summary()
        assert (
            not missing["input_ready"]
            and missing["missing_end_ms"] == WANT["gap"]["missing_end_ms"]
        )
        extra = Backfill(
            [
                row
                for row in example(gap=False)["history"]
                if row["at"][0] == missing["missing_end_ms"]
            ]
        )
        ready = (
            world.submit(MAKER, data="gap", action=campaign("demo", "B", backfill=extra))
            .wait()
            .summary()
        )
        assert ready["input_ready"] and ready["state"] == "candidate"
        moving = Quotes("X", 5, 13, 2, 1)
        evaluate_run = world.submit(moving)
        simulate_run = world.submit(moving, action=simulate)
        assert evaluate_run.summary()["hypothetical"] == simulate_run.summary()["commands"] > 0
        assert evaluate_run.summary()["commands"] == simulate_run.summary()["hypothetical"] == 0
        assert evaluate_run.result()["rows"] == simulate_run.result()["rows"]


def test_unrelated_catalog_failure_does_not_block_owned_recordings_or_withdrawal(remote):
    owner, path = remote
    with Session.connect(path) as s:
        w = s.world("paper")
        run = w.submit(MAKER, data=TAPE, action=simulate)
        private(owner.data / "gateway" / "recordings.json", {})
        with pytest.raises(Failure, match="invalid_configuration"):
            w.explain(MAKER, data="day1")
        assert w.submit(MAKER, data=TAPE).summary()["complete"]
        assert run.withdraw().receipt["plan"]["target"] == run.run
