"""Exercise grant recovery using only the disposable installed-SDK project."""

from __future__ import annotations

from contextlib import contextmanager

from .dispatch_cases import case
from .forecast_repair import connect
from .receipt_checks import DAGS, applied, counts
from .strategy_cases import DEFINITIONS, main_case

DATA, WANT = case("read_permission")
FAULTS = {
    "skip_policy": "before insert on policy begin select raise(ignore); end",
    "skip_decision": "before insert on read_decisions begin select raise(ignore); end",
    "change_version": "after insert on policy begin update policy set version=3; end",
    "change_read": "after insert on policy begin update policy set can_read=1; end",
    "abort_change": "before insert on read_decisions begin select raise(abort,'failed'); end",
}
DAMAGE = {
    "lose_policy": ("policy", "delete from policy"),
    "lose_decision": ("read_decisions", "delete from read_decisions"),
    "earlier_version": ("policy", "update policy set version=1"),
    "different_read": ("policy", "update policy set can_read=1"),
    "invalid_flag": ("policy", "update policy set can_read=7"),
    "invalid_version": ("policy", "update policy set version=2.5"),
}


@contextmanager
def damage(path, fault):
    table, sql = DAMAGE[fault]
    subject = (DATA["subject"],)
    with connect(path) as db:
        (row,) = db.execute(f"select * from {table} where subject=?", subject).fetchall()
        with db:
            db.execute(sql + " where subject=?", subject)
        try:
            yield
        finally:
            with db:
                db.execute(f"delete from {table} where subject=?", subject)
                db.execute(f"insert into {table} values(?,?,?)", tuple(row))


def pair(grant):
    assert type(grant["read"]) is bool and type(grant["version"]) is int
    return [grant["read"], grant["version"]]


def failure(reply):
    assert reply["next"] and not ({"value", "receipt", "progress"} & reply.keys())
    return dict(stage=reply["stage"], code=reply["error"])


def restart_world(control):
    control("crash", service="world")
    control("start", service="world")


def pending_activation(client, initial):
    call, control = client.call, client.operate
    # Stop just before the first command. A stale approval must never be
    # effective again even when its owner, build and input are unchanged.
    control("hold_stage", service="dag", stage="propagated")
    pending = call(
        "submit",
        request_id="permission",
        world="paper",
        dag=dict(
            kind="simulate",
            strategy=DEFINITIONS["B1"],
            recording=main_case(),
            placement="local",
            latency="exploratory",
            artifact="current",
        ),
    )
    previous = pending["progress"]
    assert previous["allowed"] and previous["stage"] == "propagated" and previous["orders"] == []
    assert previous["trace"]["decision"]["grant_revision"] == initial[1]
    control("hold_stage", service="dag", stage=None)
    return pending


def interrupted_changes(client, path, initial):
    call, control = client.call, client.operate
    held = WANT["held"]["code"]
    writes = {}
    for fault in DATA["first_write"]:
        with connect(path) as db:
            db.execute("create trigger interrupt_permission " + FAULTS[fault])
            try:
                writes[fault] = failure(control("permission", read=DATA["change"][1], expect=held))
            finally:
                db.execute("drop trigger interrupt_permission")
            for table in ("policy", "read_decisions"):
                assert not db.execute(f"select 1 from {table}").fetchone()
        assert pair(call("lookup", request_id="analyze")["grant"]) == initial
    return writes


def blocked(call, op, code):
    request = dict(request_id="analyze")
    if op == "submit":
        request.update(request_id="never-accepted", dag=DAGS["analyze"])
    return failure(call(op, **request, expect=code))


def missing_decisions(client, path):
    call, control = client.call, client.operate
    held = WANT["held"]["code"]
    faults = {}
    for fault in DATA["after_commit"]:
        with damage(path, fault):
            if fault == "lose_policy":
                restart_world(control)
            faults[fault] = {op: blocked(call, op, held) for op in DATA["actions"]}
            faults[fault]["record"] = failure(call("resume", request_id="permission", expect=held))
            faults[fault]["change"] = failure(control("permission", read=True, expect=held))
        blocked(call, "lookup", WANT["denied"])
    return faults


def exercise(client, project):
    call, control = client.call, client.operate
    path = project / "world/state.sqlite"
    current = call("lookup", request_id="analyze")
    initial = pair(current["grant"])
    pending = pending_activation(client, initial)
    previous = pending["progress"]
    before, effects = counts(project), applied(project)
    unchanged, revoke, repeat, *restore = DATA["change"]

    def change(read):
        return pair(control("permission", read=read))

    states = [change(unchanged)]
    writes = interrupted_changes(client, path, initial)
    states.append(change(revoke))
    restart_world(control)
    denied = {op: blocked(call, op, WANT["denied"])["code"] for op in DATA["actions"]}
    denied["record"] = failure(call("resume", request_id="permission", expect=WANT["denied"]))[
        "code"
    ]
    states.append(change(repeat))
    faults = missing_decisions(client, path)
    states.extend(change(read) for read in restore)
    restart_world(control)
    again = call("resume", request_id="analyze")
    assert again["receipt"] == current["receipt"] and pair(again["grant"]) == states[-1]
    assert again["progress"]["results"] == current["progress"]["results"]
    held_back = call("resume", request_id="permission")
    assert held_back["receipt"] == pending["receipt"]
    later = held_back["progress"]
    assert later["trace"]["decision"] == previous["trace"]["decision"]
    assert later["rows"] == previous["rows"] and later["orders"] == previous["orders"]
    assert later["state"] == "recovery_required" and not later["complete"]
    after = counts(project)
    assert before == after and effects == applied(project)
    with connect(project / "dag/state.sqlite") as db:
        commands = db.execute("select count(*) from paper_commands").fetchone()[0]
    grant = held_back["grant"]
    assert grant["domain"] == "recording" and later["trading"] is grant["trade"] is False
    with connect(path) as db:
        decisions = db.execute(
            "select can_read,version from read_decisions order by version"
        ).fetchall()
    result = dict(
        initial=initial,
        states=states,
        denied=denied,
        errors=writes,
        damage=faults,
        decisions=[list(row) for row in decisions],
        older_approval=later["allowed"],
        recording=dict(
            grant_revision=later["trace"]["decision"]["grant_revision"],
            current_revision=held_back["grant"]["version"],
            state=later["state"],
            domain=held_back["grant"]["domain"],
            trade=held_back["grant"]["trade"],
            orders=later["orders"],
        ),
        after_restore=dict(
            extra_receipts=after["receipts"] - before["receipts"],
            extra_runs=after["runs"] - before["runs"],
            extra_commands=commands,
            # Classify orders by the destination recorded in the grant.
            external_orders=len(later["orders"]) if grant["trade"] else 0,
        ),
    )
    verify(result)
    return result


def verify(result):
    for read, revision in [result["initial"], *result["states"]]:
        assert type(read) is bool and type(revision) is int
    assert result["initial"] == WANT["initial"] and result["states"] == WANT["after_change"]
    assert result["decisions"] == [
        [int(read), version] for read, version in WANT["after_change"][1::2]
    ]
    assert result["errors"] == dict.fromkeys(DATA["first_write"], WANT["held"])
    assert result["denied"] == dict.fromkeys([*DATA["actions"], "record"], WANT["denied"])
    assert result["damage"] == {
        key: dict.fromkeys([*DATA["actions"], "record", "change"], WANT["held"])
        for key in DATA["after_commit"]
    }
    assert result["recording"] == dict(
        grant_revision=WANT["initial"][1],
        current_revision=WANT["after_change"][-1][1],
        state=WANT["held"]["code"],
        domain="recording",
        trade=False,
        orders=[],
    )
    assert result["older_approval"] is WANT["older_approval"]
    assert result["after_restore"] == WANT["after_restore"]
