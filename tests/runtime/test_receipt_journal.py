"""Gateway-owned bindings, including legacy receipt adoption and rollback."""

from contextlib import closing
from dataclasses import replace
import sqlite3
from types import SimpleNamespace

import pytest

from qmtl_runtime.gateway import Gateway
from qmtl_runtime.journal import SCHEMA, journal
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.receipts import Key, Receipt, Receipts, initialize
from qmtl_runtime.transport import Failure, encode
from scripts.receipt_checks import DAGS, swapped


@pytest.fixture
def db():
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("pragma foreign_keys=on")
        initialize(connection, "project", migrating=False)
        yield connection


def original():
    return Receipt("s", "request", "r", b"plan", b"dag", "build", 1, "owner")


def test_missing_time_after_commit_does_not_mint_a_new_run(db):
    store = Receipts(db, "project")
    db.execute(
        "create trigger fail_clock before update on acceptance begin select raise(abort,'busy'); end"
    )
    with pytest.raises(Failure, match="receipt / recovery_required"):
        store.accept(original())
    assert store.find("s", Key.RUN, "r") == store.find("s", Key.REQUEST, "request") == original()
    assert store.find("other", Key.RUN, "r") is None


@pytest.mark.parametrize(
    "table,column,value",
    [
        ("acceptance", "accepted_ns", "42"),
        ("acceptance", "artifact", "'different'"),
        ("receipts", "identity", "X'7b7d'"),
        ("receipts", "dag", "X'7b7d'"),
        ("receipts", "subject", "'other'"),
        ("receipt_bindings", "custody", "'forged'"),
        ("receipt_bindings", "seal", "'changed'"),
        ("receipt_bindings", "imported", "1"),
    ],
)
def test_a_different_header_or_body_can_never_be_used(db, table, column, value):
    store = Receipts(db, "project")
    saved = store.accept(original())
    assert saved.durable_ns is not None
    with pytest.raises(Failure, match="recovery_required"):
        Receipts(db, "other").find("s", Key.RUN, "r")
    db.execute(f"update {table} set {column}={value}")
    for key, item in [(Key.RUN, "r"), (Key.REQUEST, "request")]:
        with pytest.raises(Failure, match="recovery_required"):
            store.find("s", key, item)


def test_failed_owner_confirmation_prevents_entire_submission(db):
    store = Receipts(db, "project")
    db.execute(
        "create trigger no_owner before insert on simulation_owner begin select raise(ignore); end"
    )
    with pytest.raises(Failure, match="receipt / recovery_required"):
        store.accept(original())
    for table in ("receipts", "acceptance", "receipt_bindings", "simulation_owner"):
        assert db.execute(f"select count(*) from {table}").fetchone()[0] == 0
    db.execute("drop trigger no_owner")
    stored = store.accept(original())
    db.execute("update simulation_owner set custody='new'")
    assert store.find("s", Key.RUN, "r") == replace(stored, custody=None)


def make_old(settings, kernel, dag):
    with journal(settings) as db:
        db.execute("drop table receipt_bindings")
        db.execute("update identity set schema_no=5")
        plan = kernel("plan", dag=DAGS["analyze"])
        identity = encode(dict(world="research", action=plan["kind"], plan=plan))
        db.execute("insert into receipts values('s','analyze','r',?,?)", (identity, encode(dag)))
        db.execute("insert into acceptance values('r','original',1,null)")
        db.commit()


@pytest.mark.parametrize("switched", [False, True])
def test_schema_five_adoption_checks_definition_before_lookup(tmp_path, kernel_path, switched):
    settings = SimpleNamespace(
        role="gateway", root=tmp_path, project="project", channel=lambda name: None
    )
    with Kernel(kernel_path) as kernel:
        make_old(settings, kernel, swapped() if switched else DAGS["analyze"])
        for _ in range(2):
            with journal(settings) as db:
                assert db.execute("select schema_no from identity").fetchone()[0] == SCHEMA
                service = Gateway(settings, db, kernel, lambda *args: pytest.fail("unexpected policy request"))
                request = dict(op="lookup", request_id="analyze")
                if switched:
                    with pytest.raises(Failure, match="receipt / recovery_required"):
                        service._lookup("s", request)
                else:
                    receipt = service._lookup("s", request)
                    assert receipt.run == "r" and receipt.artifact == "original" and receipt.imported
                    assert receipt.durable_ns is None


def test_adoption_failure_keeps_schema_and_next_attempt_can_recover(tmp_path, kernel_path):
    settings = SimpleNamespace(role="gateway", root=tmp_path, project="project")
    with Kernel(kernel_path) as kernel:
        make_old(settings, kernel, DAGS["analyze"])
    with closing(sqlite3.connect(tmp_path / "state.sqlite")) as db:
        row = db.execute("select dag from receipts").fetchone()
        db.execute("update receipts set dag=5")
        db.commit()
        with pytest.raises(Failure, match="receipt / recovery_required"), journal(settings):
            pytest.fail("damaged header accepted")
        assert db.execute("select schema_no from identity").fetchone()[0] == 5
        assert (
            db.execute("select count(*) from sqlite_master where name='receipt_bindings'").fetchone()[0]
            == 0
        )
        db.execute("update receipts set dag=?", row)
        db.commit()
    with journal(settings) as upgraded:
        store = Receipts(upgraded, "project")
        assert store.find("s", Key.RUN, "r").dag == row[0]
