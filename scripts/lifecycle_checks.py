"""Use installed authors and a separate operator to recover one paper request."""

from contextlib import ExitStack, closing
import sqlite3

from .campaign_cases import review
from .campaign_checks import deployment, prepare, reader
from .lifecycle_cases import SCENARIO, WANT, check_stage
from .sdk_conformance import control, emit, read_json

SLOT = SCENARIO["slot"]
CLIENTS = {"python": "qmtl", "rust": "qmtl-rs"}


def failure(lab, action, reason):
    lab.send(action, SLOT)
    result = read_json(lab.process)
    assert result["error"] == reason and result["next"], result
    assert not {"receipt", "progress", "value"} & result.keys()


def lost(lab):
    control(lab.socket, "hold_stage", service="gateway", stage="accepted")
    control(lab.socket, "lose_response", request_id=SLOT, fault={"operation": "submit", "missing": 1})
    failure(lab, "submit", "outcome_unknown")
    assert control(lab.socket, "lose_response", fault="finish") == {"matches": WANT["submissions"]}
    # Only the caller's request key remains. No receiving session saw the run ID.
    control(lab.socket, "crash", service="gateway")
    control(lab.socket, "start", service="gateway")
    accepted = lab.author("lookup", SLOT)
    assert accepted["progress"]["stage"] == "accepted" and "lifecycle" not in accepted["progress"]
    control(lab.socket, "hold_stage", service="gateway", stage=None)
    candidate = lab.author("resume", SLOT)
    assert candidate["receipt"] == accepted["receipt"]
    check_stage(candidate, 0)
    return candidate


def two_readers(left, right, first, second):
    # Issue both reads before waiting for either SDK.
    for lab in (left, right):
        lab.send("lookup", SLOT)
    for lab, saved in ((left, first), (right, second)):
        reply = lab.receive(SLOT)
        assert reply["receipt"] == saved["receipt"] and reply["progress"] == saved["progress"]


def withdraw(lab, candidate):
    receipt = candidate["receipt"]

    def query(action, step):
        value = lab.author(action, SLOT)
        assert value["receipt"] == receipt
        check_stage(value, step)
        return value

    committed = lab.commit(candidate)
    check_stage(committed, 2)
    control(lab.socket, "hold_stage", service="dag", stage="first_record")
    first = query("resume", 4)
    assert first["progress"]["allowed"] and not first["progress"]["complete"]
    for role in ("dag", "world"):
        control(lab.socket, "crash", service=role)
        control(lab.socket, "start", service=role)
        current = query("lookup", 4)["progress"]
        assert current["state"] == "recheck_required" and current["allowed"] is WANT["restart_allowed"]
        assert current["posted"] == first["progress"]["posted"]
    control(lab.socket, "permission", read=False)
    failure(lab, "lookup", WANT["denied"])
    control(lab.socket, "permission", read=True)
    held = query("lookup", 4)
    assert not held["progress"]["allowed"]
    stop = review(held, "stop", "halt", scope="strategy")
    result = lab.operate(stop)
    assert result["pending"] == [receipt["run"]]
    query("lookup", 5)
    control(lab.socket, "hold_stage", service="dag", stage="propagated")
    query("resume", 6)
    control(lab.socket, "hold_stage", service="dag", stage=None)
    stopped = query("resume", 7)
    assert stopped["progress"]["complete"] and lab.operate(stop) == result
    late = review(stopped, "notice", "late", notice=WANT["late_fill"])
    assert lab.operate(late)["notice_applied"]
    final = query("lookup", 8)
    assert final["progress"]["state"] == WANT["after_stop"]
    assert final["progress"]["orders"] == first["progress"]["orders"]
    return final


def verify_reopen(lab, project, final):
    latest = lab.author("trace", SLOT)
    assert latest["receipt"] == final["receipt"]
    p = check_stage(latest, 8)
    for field in ("proof", "lifecycle", "orders", "posted", "stops"):
        assert p[field] == final["progress"][field], field
    assert p["complete"] and not p["allowed"] and p["trade"] is WANT["trade"]
    path = (project / "gateway/state.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(path, uri=True)) as db:
        runs = list(db.execute("select run from receipts where request_id=?", (SLOT,)))
        assert len(runs) == WANT["runs"] and runs[0][0] == latest["receipt"]["run"]


def lifecycle_checks(install, pki):
    directory = install.root / "lifecycle-data"
    prepare(directory, False)
    clients = [CLIENTS[language] for language in SCENARIO["clients"]]
    for mode in SCENARIO["modes"]:
        local = mode == "pseudo-distributed"
        with ExitStack() as stack:
            pairs = []
            for sdk in clients:
                label = f"trail-{mode}-{sdk}"
                session = deployment(install, sdk, mode, pki, label, directory)
                lab = stack.enter_context(session)
                candidate = lost(lab)
                pairs.append((lab, candidate, label))
            (left, first, _), (right, second, _) = pairs
            assert first["receipt"]["project"] != second["receipt"]["project"]
            two_readers(left, right, first, second)
            done = []
            for (lab, candidate, label), peer in zip(pairs, reversed(clients), strict=True):
                # Local ownership is exclusive. A distributed project can
                # also have two languages reading the exact same receipt.
                if not local:
                    target = ["connect", install.root / (label + ".json")]
                    with reader(install, peer, target, lab.socket, directory) as guest:
                        two_readers(lab, guest, candidate, candidate)
                done.append((label, peer, withdraw(lab, candidate)))
        for label, peer, final in done:
            with deployment(install, peer, mode, pki, label, directory) as reopened:
                verify_reopen(reopened, install.root / label, final)
        emit(stage="world_lifecycle", mode=mode, recovered=len(done), resubmitted=0, trade=False)
