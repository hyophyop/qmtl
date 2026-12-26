"""A read is conditional on a current, confirmed WorldService decision."""

from contextlib import closing
from types import SimpleNamespace
import sqlite3

import pytest

from qmtl_runtime import permissions, receipts
from qmtl_runtime.gateway import Gateway
from qmtl_runtime.journal import SCHEMA, journal
from qmtl_runtime.transport import Failure, encode
from scripts.permission_checks import DATA, WANT, FAULTS, damage


SUBJECT = DATA["subject"]


def world(root):
    return SimpleNamespace(role="world", root=root, project="project")


def pair(access):
    return [access.read, access.version]


def test_policy_repeat_is_read_only_and_independent(tmp_path):
    with journal(world(tmp_path)) as db:
        policy = permissions.Permissions(db)
        assert pair(policy.current(SUBJECT)) == WANT["initial"]
        observed = []
        for read in DATA["change"]:
            previous = policy.current(SUBJECT)
            before = db.total_changes
            decision = policy.change(SUBJECT, read)
            if read == previous.read:
                assert db.total_changes == before
            assert policy.current(SUBJECT) == decision
            assert pair(policy.current(DATA["other"])) == WANT["initial"]
            observed.append(pair(decision))
        assert observed == WANT["after_change"]
        assert not db.in_transaction


@pytest.mark.parametrize("fault", DATA["first_write"])
def test_unconfirmed_write_keeps_both_previous_records(tmp_path, fault):
    with journal(world(tmp_path)) as db:
        policy = permissions.Permissions(db)
        db.execute("create trigger interrupt_permission " + FAULTS[fault])
        with pytest.raises(Failure, match="policy / recovery_required"):
            policy.change(SUBJECT, False)
        assert pair(policy.current(SUBJECT)) == WANT["initial"]
        db.execute("drop trigger interrupt_permission")
        revoked = policy.change(SUBJECT, False)
        db.execute(
            "create trigger keep_revocation before update on policy begin select raise(ignore); end"
        )
        with pytest.raises(Failure, match="policy / recovery_required"):
            policy.change(SUBJECT, True)
    with journal(world(tmp_path)) as db:
        assert permissions.Permissions(db).current(SUBJECT) == revoked


@pytest.mark.parametrize("fault", DATA["after_commit"])
def test_reopening_does_not_recreate_an_approval(tmp_path, fault):
    with journal(world(tmp_path)) as db:
        revoked = permissions.Permissions(db).change(SUBJECT, False)
    with damage(tmp_path / "state.sqlite", fault), journal(world(tmp_path)) as db:
        policy = permissions.Permissions(db)
        assert pair(policy.current(DATA["other"])) == WANT["initial"]
        for read in (True, False):
            with pytest.raises(Failure, match="policy / recovery_required"):
                policy.change(SUBJECT, read)
    with journal(world(tmp_path)) as db:
        assert permissions.Permissions(db).current(SUBJECT) == revoked


@pytest.mark.parametrize("revision", [None, "1", 1.0, True, 0, -1, 2**63])
def test_invalid_revision_never_becomes_a_grant(revision):
    with pytest.raises(Failure, match="policy / recovery_required"):
        permissions.admitted(dict(read=True, version=revision))


def test_boundary_rejects_non_boolean_and_exhausted_revisions():
    with pytest.raises(Failure, match="invalid_input"):
        permissions.INITIAL.change(1)
    with pytest.raises(Failure, match="recovery_required"):
        permissions.admitted(dict(read=1, version=2))
    with pytest.raises(Failure, match="recovery_required"):
        permissions.Access(False, 2**63 - 1).change(True)


def test_latest_lost_decision_is_not_replaced_by_an_older_matching_setting(tmp_path):
    with journal(world(tmp_path)) as db:
        policy = permissions.Permissions(db)
        for read in (False, True, False):
            policy.change(SUBJECT, read)
        with db:
            db.execute("delete from read_decisions where version>=3")
        with pytest.raises(Failure, match="policy / recovery_required"):
            policy.current(SUBJECT)


def historical(root, schema, rows):
    with closing(sqlite3.connect(root / "state.sqlite")) as db, db:
        db.execute("create table identity(id integer primary key, role, project, schema_no)")
        db.execute("insert into identity values(1,'world','project',?)", (schema,))
        db.execute(permissions.POLICY)
        db.executemany("insert into policy values(?,?,?)", rows)


@pytest.mark.parametrize("schema", [2, 3, 4, 5, 6])
def test_upgrade_preserves_existing_settings_even_from_an_initial_noop(tmp_path, schema):
    rows = [(str(i), *row) for i, row in enumerate(DATA["legacy"])]
    historical(tmp_path, schema, rows)
    for _ in range(2):
        with journal(world(tmp_path)) as db:
            policy = permissions.Permissions(db)
            assert db.execute("select schema_no from identity").fetchone()[0] == SCHEMA
            for subject, read, revision in rows:
                assert pair(policy.change(subject, read)) == [read, revision]


@pytest.mark.parametrize("bad", [("invalid subject", 0, 2), ("wrong", 7, 2), ("wrong", 1, 1)])
def test_upgrade_requires_every_decision_or_rolls_back(tmp_path, bad):
    historical(tmp_path, 6, [(SUBJECT, 0, 2), bad])
    with pytest.raises(Failure, match="policy / recovery_required"), journal(world(tmp_path)):
        pytest.fail("imported invalid decision")
    with closing(sqlite3.connect(tmp_path / "state.sqlite")) as db:
        assert db.execute("select schema_no from identity").fetchone()[0] == 6
        assert not db.execute("select 1 from sqlite_master where name='read_decisions'").fetchone()
        with db:
            db.execute("delete from policy where subject<>?", (SUBJECT,))
    with journal(world(tmp_path)) as db:
        assert pair(permissions.Permissions(db).current(SUBJECT)) == [False, 2]


@pytest.mark.parametrize("missing", [True, False])
def test_schema_six_receipts_are_never_resealed(tmp_path, missing):
    settings = SimpleNamespace(role="gateway", root=tmp_path, project="project")
    with journal(settings) as db:
        original = receipts.Receipts(db, "project").accept(
            receipts.Receipt(SUBJECT, "req", "run", b"plan", b"dag", "old", 1, None)
        )
        with db:
            db.execute("update identity set schema_no=6")
            if missing:
                db.execute("delete from receipt_bindings")
    with journal(settings) as db:
        gateway = receipts.Receipts(db, "project")
        if missing:
            with pytest.raises(Failure, match="receipt / recovery_required"):
                gateway.find(SUBJECT, receipts.Key.RUN, "run")
        else:
            assert gateway.find(SUBJECT, receipts.Key.RUN, "run") == original


@pytest.mark.parametrize("op", DATA["actions"])
@pytest.mark.parametrize(
    "observed,outcome", list(zip(DATA["observed"], WANT["observed"], strict=True))
)
def test_gateway_checks_revision_before_execution_and_disclosure(op, observed, outcome, tmp_path):
    grants = iter(observed)
    forwarded = []

    def observe(request):
        if request["op"] == "admit":
            return dict(read=True, version=next(grants))
        forwarded.append(request)
        return {"state": "complete"}

    settings = SimpleNamespace(
        role="gateway",
        project="project",
        root=tmp_path,
        artifact="build",
        channel=lambda role: SimpleNamespace(call=observe),
    )
    with journal(settings) as db:
        service = Gateway(
            settings, db, lambda name, **kwargs: dict(kind="analyze"),
            lambda *args: settings.channel("world").call({"op": "admit"}),
        )
        identity = encode(dict(world="research", action="analyze", plan=dict(kind="analyze")))
        service.receipts.accept(
            receipts.Receipt(SUBJECT, "req", "run", identity, b"{}", "build", 1, None)
        )
        request = dict(op=op, request_id="req")
        if op == "submit":
            request.update(world="research", dag={})
        if outcome == "current":
            response = service.handle(SUBJECT, request, False)
            assert response["receipt"]["run"] == "run"
            assert response["grant"]["version"] == observed[-1]
        else:
            with pytest.raises(Failure, match=f"policy / {outcome}") as error:
                service.handle(SUBJECT, request, False)
            assert "same ID" in error.value.remedy
        assert len(forwarded) == int(observed[0] == observed[1])
        assert db.execute("select count(*) from receipts").fetchone()[0] == 1


@pytest.mark.parametrize("op", ["ready", "submit"])
def test_gateway_withholds_positions_and_new_acceptance_after_regrant(op, tmp_path):
    from qmtl_runtime.config import PROTOCOL

    revisions = iter([1, 3] if op == "ready" else [1, 1, 3])
    calls = []

    def channel(role):
        def respond(request):
            calls.append(request["op"])
            if request["op"] == "health":
                return dict(
                    project="project",
                    service=role,
                    mode="distributed",
                    protocol=PROTOCOL,
                    kernel=True,
                )
            if request["op"] == "admit":
                return dict(read=True, version=next(revisions))
            assert request["op"] == "status"
            return dict(events=True, storage=True, positions=[{"private": True}])

        return SimpleNamespace(project="project", call=respond)

    settings = SimpleNamespace(
        role="gateway",
        project="project",
        root=tmp_path,
        artifact="build",
        channel=channel,
        identity=lambda: {"owner": "operator"},
        mode="distributed",
    )
    with journal(settings) as db:
        service = Gateway(
            settings, db, lambda name, **kwargs: dict(kind="analyze"),
            lambda *args: settings.channel("world").call({"op": "admit"}),
        )
        request = dict(op=op)
        if op == "submit":
            request.update(world="research", request_id="new", dag={})
        with pytest.raises(Failure, match="policy / permission_changed"):
            service.handle(SUBJECT, request, False)
        assert calls[-2:] == ["status", "admit"]
        assert db.execute("select count(*) from receipts").fetchone()[0] == 0
