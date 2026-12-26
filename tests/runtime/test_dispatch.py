import sqlite3
import json
from pathlib import Path

import pytest

from qmtl_runtime.dispatch import Authority, Journal, recoverable
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import (
    amend,
    cancel,
    case,
    config,
    cut,
    fact,
    grant,
    prepared,
    purpose,
    quote,
    record,
    reference,
    request,
    reserve,
    revoke,
    send,
    trade,
)
from scripts.dispatch_trial import crash_trial, first_difference, same, wait_trial


def test_delayed_record_preconditions(tmp_path, kernel_path):
    data, expected = case("dispatch_recovery")
    results = wait_trial(tmp_path, kernel_path)
    rows = [results[k] for k in data["changes"]]
    assert [x["consumed"] for x in rows] == expected["consumed"]
    assert [int(x["bytes"] > 0) for x in rows] == expected["consumed"]
    assert [x["reason"] for x in rows] == expected["declined"]
    for row in rows:
        assert row["reserved"] == data["size"]
        assert row["elapsed_ns"] == sorted(row["elapsed_ns"])


@pytest.mark.parametrize("point", case("dispatch_recovery")[0]["interruptions"])
@pytest.mark.parametrize("authority", [Authority.SENDER, Authority.PROCESS_WAL])
def test_process_killed_after_consume(tmp_path, kernel_path, point, authority):
    _, expected = case("dispatch_recovery")
    result = crash_trial(tmp_path, kernel_path, point, authority)
    for key, value in expected["after_loss"].items():
        assert result["restored"].get(key, result.get(key)) == value
    assert result["consumption"]["consumed"]
    assert result["consumption"]["command"]["id"] == "O8"
    assert result["restored"]["pending"] == [result["consumption"]["order"]]


def apply_in_two_sessions(root, kernel_path, settings, events, split):
    path = root / "journal"
    with Kernel(kernel_path) as kernel:
        expected = reference(kernel, settings, events)
    with Journal(path, kernel_path, settings, create=True) as journal:
        prefix = record(journal, events[:split])
    with Journal(path, kernel_path, settings) as journal:
        same(expected[:split], journal.read().frames)
        suffix = record(journal, events[split:], split + 1)
        same(expected, journal.read().frames)
    receipts = prefix + suffix
    same(expected, [entry.frame for entry in receipts])
    return receipts


@pytest.mark.parametrize("side", ["orders", "inventory"])
def test_no_mixed_snapshot_or_duplicate_trigger_after_reopen(tmp_path, kernel_path, side):
    data, expected = case("recording_service")
    r = request(n=5)
    goal = data["mixed_fill"]["target"]

    def target(t):
        return fact(t, "target", order=r["id"], goal=goal)

    events = [
        *prepared(r),
        send(r),
        trade(r, 5, 3, "F0"),
        target(6),
        fact(7, "stage", order=r["id"], id="F8", side=side, size=1),
        target(8),
        fact(9, "finish", order=r["id"], id="other"),
        target(10),
        fact(11, "finish", order=r["id"], id="F8"),
        target(12),
        trade(r, 13, k="F8"),
        target(14),
    ]
    rows = [x.frame for x in apply_in_two_sessions(tmp_path, kernel_path, config(), events, 7)]
    mixed = rows[6]
    assert mixed["projection"] == ([3, 1] if side == "orders" else [4, 2])
    assert recoverable(mixed)["action"] == "reconcile"
    assert [rows[i]["mixed"] for i in range(6, 11)] == [True] * 4 + [False]
    assert rows[8]["reason"] == "recovery_required"
    assert [r["trigger"] for r in rows if "trigger" in r] == [["O8", "F0"], ["O8", "F8"]]
    actual = [rows[i].get("reason", rows[i].get("quantity")) for i in (5, 7, 9, 11)]
    assert actual == expected["additional"] and rows[-1]["quantity"] == 3
    assert [rows[i]["projection"] for i in (5, 11, 13)] == [[3, 2], [4, 1], [4, 1]]


def shared_account():
    data, expected = case("shared_account")
    w = request(data["order"]["id"], data["order"]["quantity"])
    b = request("other", data["contender"]["quantity"], world="W2", market="Y")
    grants = [quote(), grant(w), grant(w, action="cancel"), quote(market="Y"), grant(b)]
    main = [
        reserve(w),
        send(w),
        fact(5, "inspect"),
        revoke(w, 6),
        cancel(w, 7, 2),
        trade(w, 8),
        trade(w, 9),
        fact(10, "inspect"),
        fact(11, "cancel_final", id="K", cumulative=1),
    ]
    return config(data["capacity"]), grants, main, b, expected


def test_shared_account_recovery_and_recheck(tmp_path, kernel_path):
    settings, intro, main, b, expected = shared_account()
    records = apply_in_two_sessions(tmp_path, kernel_path, settings, intro + main, len(intro) + 2)
    observed = [r.frame for r in records[len(intro) :]]
    for key in ("used", "reserved", "available"):
        assert [x[key] for x in observed] == expected[key]
    assert [x["available"] >= b["quantity"] for x in observed] == expected["contender_fits"]
    divergent = [*observed]
    divergent[5] = {**divergent[5], "reserved": 0}
    assert first_difference(observed, divergent)["row"] == 6
    assert first_difference(observed, observed[:-1])["row"] == 9
    assert observed[5]["trigger"][1] == expected["duplicate_fills"][0]
    assert observed[6]["result"] == "unchanged"
    released = observed[-1]["version"]
    with Journal(tmp_path / "journal", kernel_path, settings) as journal:
        assert (
            journal.apply("late", reserve(b, 12, released, deadline=11)).frame["reason"]
            == "deadline_exceeded"
        )
        journal.apply("withdraw", revoke(b, 13))
        assert journal.apply("stale", reserve(b, 14, released)).frame["reason"] == "revoked"
        journal.apply("renew", grant(b, 15, revision=2))
        assert journal.apply("reserve", reserve(b, 15, released)).frame["available"] == 0
        journal.apply("stop", revoke(b, 16, revision=2))
        assert journal.apply("open", send(b, 16, released + 1)).frame["reason"] == "revoked"
        assert (
            journal.apply("undo", fact(17, "release", epoch=1, order="other")).frame["available"] == 5
        )
        assert journal.apply("old", grant(b, 17)).frame["reason"] == "stale_policy"


@pytest.mark.parametrize("first", ["X", "Y"])
def test_two_markets_contend_for_same_five(tmp_path, kernel_path, first):
    settings, intro, main, b, expected = shared_account()
    w = request("other", 5, world="W2", market=first)
    other = request("race", 5, world="W2", market="X" if first == "Y" else "Y")
    more = [
        grant({**b, "scope": [*b["scope"][:3], "X"]}, 11),
        reserve(w, 12, 5),
        reserve(other, 12, 5),
        reserve(other, 13, 6),
        fact(14, "transfer", epoch=1),
        send(w, 15, 6),
        grant(w, 16, revision=2, epoch=2),
        send(w, 16, 7, epoch=2),
    ]
    records = apply_in_two_sessions(
        tmp_path, kernel_path, settings, intro + main + more, len(intro) + len(main) + 2
    )
    last = [x.frame for x in records[-7:]]
    assert [{k: v[k] for k in ("used", "reserved", "available")} for v in last] == [
        expected["after_winner"]
    ] * 7
    assert [last[i]["reason"] for i in (1, 2, 4, 6)] == [
        "reservation_conflict",
        "insufficient_limit",
        "ownership_lost",
        "invalid_reservation",
    ]


@pytest.mark.parametrize("version", [1, 2])
def test_activation_pending_amendment_and_distinct_cancel_grant(tmp_path, kernel_path, version):
    r = request()
    settings = config(version=version)
    events = [
        *prepared(r),
        send(r),
        fact(100, "accepted", order="O8", post_only=False),
        grant(r, 100, action="cancel"),
        cancel(r, 109, 3),
        trade(r, 119, 1),
        amend(r, 120, 3),
        trade(r, 121, 4),
        trade(r, 122, 4),
        fact(123, "deny", id="M"),
        amend(r, 124, 6, k="M2"),
        fact(125, "deny", id="M2"),
        fact(125, "gap", market="X"),
        revoke(r, 126),
        amend(r, 127, 8, k="M3"),
        cancel(r, 128, 8),
        cancel(r, 129, 8),
        trade(r, 130),
        trade(r, 130, k="F2"),
        fact(131, "cancel_final", id="K", cumulative=4),
        fact(132, "cancel_final", id="K", cumulative=5),
    ]
    rows = [x.frame for x in apply_in_two_sessions(tmp_path, kernel_path, settings, events, 10)]
    assert rows[6]["reason"] == "cancel_restricted"
    assert rows[7]["reason"] == "not_active"
    assert rows[8]["command"]["quantity"] == 10
    assert [row["reserved"] for row in rows[9:12]] == [6, 6, 6]
    assert [row["orders"][0]["price"] for row in rows[9:12]] == [4, 4, 4]
    assert rows[12]["command"]["quantity"] == (10 if version == 1 else 6)
    assert rows[16]["reason"] == "gap"
    assert rows[17]["command"]["action"] == "cancel"
    assert rows[18]["reason"] == "already_consumed"
    assert rows[19]["reason"] == "conflict"
    assert [r["reserved"] for r in rows[19:]] == [6, 5, 5, 0]
    assert rows[21]["reason"] == "recovery_required"
    assert rows[-1]["used"] == 5


def test_separate_inquiry_and_competing_revocation(kernel_path):
    r = request()

    def check(t, action):
        return fact(t, "check", scope=r["scope"], purpose=purpose(r, action), cut=cut())

    events = [
        *prepared(r),
        send(r),
        revoke(r, 5),
        fact(6, "gap", market="X"),
        check(7, "query"),
        grant(r, 7, action="query", expires=9),
        check(8, "query"),
        check(9, "query"),
        cancel(r, 10, 2),
        grant(r, 11, action="cancel"),
        cancel(r, 11, 2, channel=False),
        cancel(r, 12, 2),
        grant(r, 13, action="reconcile"),
        check(14, "reconcile"),
    ]
    with Kernel(kernel_path) as kernel:
        rows = reference(kernel, config(), events)
    assert [rows[i].get("reason", rows[i]["result"]) for i in (6, 8, 9, 10, 12, 13, 15)] == [
        "missing_authority",
        "stored",
        "expired",
        "missing_authority",
        "channel_unavailable",
        "consumed",
        "stored",
    ]


def test_corruption_conflict_and_insufficient_history(tmp_path, kernel_path):
    path = tmp_path / "ledger"
    with pytest.raises(Failure, match="missing_journal"):
        Journal(path, kernel_path, config())
    with Journal(path, kernel_path, config(), create=True) as journal:
        record(journal, prepared(request()))
        with pytest.raises(Failure, match="request_conflict"):
            journal.apply("e1", quote(n=2))
        attempt = send(request())
        attempt["cut"]["recorded"] = "host"
        with pytest.raises(Failure, match="invalid_input"):
            journal.apply("claim", attempt)
        with pytest.raises(Failure, match="unsupported_schema"):
            journal.apply("target", {**send(request()), "live": True})
        assert len(journal.read().keys) == 3
    with pytest.raises(Failure, match="recovery_required"):
        Journal(path, kernel_path, config(limit=12))
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute("delete from entries where n=3")
    finally:
        db.close()
    with pytest.raises(Failure, match="recovery_required"):
        Journal(path, kernel_path, config())


def test_d5_committed_applied_expiry_and_unknown_spread(kernel_path):
    data, expected = case("authority")
    rule = data["revocation"]
    found = []
    with Kernel(kernel_path) as kernel:
        for policy in rule["cases"]:
            r = request()
            head = prepared(r)
            bound = [policy["max_gap"], 0] if policy["guaranteed"] else None
            head.append(
                grant(
                    r, 3, bound=bound, committed=rule["committed"], revision=2, expires=rule["expires"]
                )
            )
            if policy["applied"] is not None and policy["applied"] <= policy["check"]:
                head.append(revoke(r, policy["applied"], revision=2, committed=rule["committed"]))
            row = reference(kernel, config(), head + [send(r, policy["check"])])[-1]
            found.append(
                {"unbounded_revocation": "hold", "revoked": "block", "expired": "block", None: "pass"}[
                    row.get("reason")
                ]
            )
    assert found == expected["revocation_gate"]


@pytest.mark.parametrize("reply_order", case("dispatch_recovery")[0]["batches"])
def test_respond_to_issuer_not_batch_position(kernel_path, reply_order):
    a, b = request(n=5), request("O9", 5)
    orders = [*prepared(a), send(a), reserve(b, 5, 2), send(b, 6, 3)]
    replies = [fact(7, "ack" if k == "O8" else "deny", id=k) for k in reply_order]
    with Kernel(kernel_path) as kernel:
        last = reference(kernel, config(), orders + replies)[-1]
    assert last["reserved"] == 5
    assert [(o["id"], o["status"]) for o in last["orders"]] == [("O8", "live"), ("O9", "rejected")]


def test_reject_unknown_rule_and_refresh_after_gap(kernel_path):
    r = request()
    events = [
        *prepared(r),
        quote(3, 3),
        send(r),
        quote(5, 4),
        send(r, 6, source=("day", 4)),
        quote(7, 1, session="next", reset=True),
        send(r, 8),
        send(r, 9, source=("next", 1)),
    ]
    with Kernel(kernel_path) as kernel:
        with pytest.raises(Failure, match="unsupported_rule"):
            reference(kernel, config(version=999), events)
        rows = reference(kernel, config(), events)
    assert [rows[n]["reason"] for n in [4, 6, 8]] == ["gap", "gap", "stale_quote"]
    assert rows[-1]["result"] == "consumed"


def test_sealed_failure_scope():
    host = json.loads(Path("verification/m5-host.json").read_text())
    local = json.loads(Path("verification/m5-process.json").read_text())
    data, expected = case("dispatch_recovery")
    assert [local["waiting"][k]["reason"] for k in data["changes"]] == expected["declined"]
    assert [v["interruption"] for v in local["process"]] == data["interruptions"]
    assert host["host"][0] != host["sender"][0]
    assert host["control"] == "recovery_required"
    assert host["same_request_duplicate"] and host["old_epoch"] == "ownership_lost"
    after = host["after_loss"]
    assert after["digest"] == host["before_loss"]["digest"]
    assert after["epoch"] == host["before_loss"]["epoch"] + 1
    assert after["pending"] == [host["before_loss"]["order"]]
    for key, value in expected["after_loss"].items():
        assert after[key] == value
    for entry in local["process"]:
        assert entry["consumption"] == host["before_loss"]
        assert entry["resends"] == 0
        assert entry["restored"]["pending"] == after["pending"]
        assert entry["elapsed_ns"] == sorted(entry["elapsed_ns"])
    assert host["elapsed_ns"] == sorted(host["elapsed_ns"])


@pytest.mark.parametrize("mode", [Authority.SENDER, Authority.PROCESS_WAL])
def test_scope_cannot_change_after_creation(tmp_path, kernel_path, mode):
    data, expected = case("account_actions")
    assert [mode.coverage == k for k in data["failure_scope"]] == expected["process_wal_eligible"]
    proof = tmp_path / "proof"
    r = request()
    with Journal(proof, kernel_path, config(), location=mode, create=True) as j:
        record(j, prepared(r))
        assert j.apply("attempt", send(r)).outbound
    for different in set(Authority) - {mode}:
        with pytest.raises(Failure, match=expected["wrong_sync_reopen"]):
            Journal(proof, kernel_path, config(), location=different)
    with Journal(proof, kernel_path, config(), location=mode) as j:
        assert j.apply("attempt", send(r)).outbound is None
    with Journal(
        tmp_path / "strict", kernel_path, config(required="host"), location=mode, create=True
    ) as j:
        assert record(j, prepared(r))[-1].frame["reserved"] == 10
        effect = j.apply("attempt", send(r))
        assert effect.outbound is None
        assert effect.frame.get("reason") == "recovery_required"
