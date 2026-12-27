"""Positions and asynchronous responses through the recording and kernel boundaries."""

import pytest
from qmtl_runtime.dispatch import Journal, command_record
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Failure, encode

from scripts.dispatch_cases import (
    amend,
    cancel,
    case,
    config,
    fact,
    grant,
    quote,
    reference,
    request,
    reserve,
    revoke,
    send,
    trade,
)
from scripts.dispatch_trial import same

DATA, WANT = case("dispatch_ordering")
ORDER = request(DATA["order"], DATA["lots"])
SETTINGS = config(DATA["limit"])


def observation(action, at, *point):
    if action == "gap":
        return fact(at, "gap", market=DATA["market"])
    session, n, expiry = point
    return quote(at, n, DATA["market"], session, expiry, action == "resync")


def quote_path(name):
    changes, at, source = DATA["cases"][name]
    return [
        observation("quote", 1, *DATA["initial"]),
        grant(ORDER),
        reserve(ORDER, t=DATA["reserve_us"]),
        *(observation(*row) for row in changes),
        send(ORDER, at, source=source),
    ]


def notice(at, action, identity, *amount):
    if action == "accepted":
        return fact(at, action, order=ORDER["id"], post_only=identity)
    if action == "trade":
        return trade(ORDER, at, *amount, k=identity)
    if action in ("cancel", "amend"):
        return (cancel if action == "cancel" else amend)(ORDER, at, *amount, k=identity)
    if action == "deny":
        return fact(at, action, id=identity)
    assert action == "cancel_final"
    return fact(at, action, id=identity, cumulative=amount[0])


def notice_path(name):
    return [
        quote(expires=DATA["notice_expiry_us"]),
        grant(ORDER),
        grant(ORDER, action="cancel"),
        reserve(ORDER),
        send(ORDER),
        *(notice(*row) for row in DATA["notices"][name]),
    ]


def status(frame):
    return frame.get("reason", frame["result"])


def notice_totals(rows):
    final = rows[-1]
    return [
        [status(f) for f in rows],
        [f["trigger"][1] for f in rows if "trigger" in f],
        final["used"],
        final["reserved"],
        final["available"],
        sum("command" in f for f in rows),
    ]


def replay(root, kernel_path, events, split):
    """Compare full, one-input, maximum ready prefix and resumed runs frame by frame."""
    with Kernel(kernel_path) as kernel:
        expected = reference(kernel, SETTINGS, events)
    offered = tuple((f"e{i}", e) for i, e in enumerate(events))
    outgoing = [encode(command_record(row)) if "command" in row else None for row in expected]
    for name, groups in (("single", [offered]), ("resume", [offered[:split], offered[split:]])):
        seen = []
        for i, remaining in enumerate(groups):
            with Journal(root / name, kernel_path, SETTINGS, create=i == 0) as journal:
                same(expected[: len(seen)], journal.read().frames)
                while remaining:
                    latest = journal.apply_ready(remaining if name == "resume" else remaining[:1])
                    seen.extend(latest)
                    remaining = remaining[len(latest) :]
                same(expected[: len(seen)], journal.read().frames)
                for j, entry in enumerate(seen):
                    if entry.outbound is not None:
                        duplicate = journal.apply(*offered[j])
                        assert duplicate.duplicate and duplicate.outbound is None
                        assert duplicate.frame == entry.frame
        same(expected, [x.frame for x in seen])
        same(outgoing, [x.outbound for x in seen])
    return expected


@pytest.mark.parametrize("name", WANT["cases"])
def test_resync_and_original_expiry(tmp_path, kernel_path, name):
    events = quote_path(name)
    # Restart before the final resync, or right at the issue cut.
    split = len(events) - 2 if len(events) > 5 else len(events) - 1
    rows = replay(tmp_path, kernel_path, events, split)
    last, send_result, count = WANT["cases"][name]
    assert status(rows[-2] if len(rows) > 4 else rows[0]) == last
    assert status(rows[-1]) == send_result
    assert sum("command" in row for row in rows) == count
    assert all((row["reserved"], row["used"], row["available"]) == (5, 0, 1) for row in rows[2:])


@pytest.mark.parametrize("name", WANT["notices"])
def test_receipts_do_not_reverse_an_applied_fill(tmp_path, kernel_path, name):
    events = notice_path(name)
    rows = replay(tmp_path, kernel_path, events, 6)
    assert notice_totals(rows[5:]) == WANT["notices"][name]
    for row in rows[5:]:
        (order,) = row["orders"]
        assert order["scope"] == ORDER["scope"] and order["id"] == ORDER["id"]
        assert (order["filled"], order["reserved"]) == (row["used"], row["reserved"])
        assert row["used"] + row["reserved"] + row["available"] == SETTINGS["limit"]


@pytest.mark.parametrize("side", ["orders", "inventory"])
def test_receipt_at_partial_fill_and_unrelated_gap(tmp_path, kernel_path, side):
    receipt = fact(5, "accepted", order="O8", post_only=False)
    events = notice_path("fill_first")[:5] + [
        fact(5, "stage", order="O8", id="F", size=1, side=side),
        receipt,
        fact(6, "gap", market="X"),
        fact(7, "finish", order="O8", id="F"),
        dict(receipt, at=8),
        trade(ORDER, 9, 1, "F"),
        trade(ORDER, 10, 2, "G"),
        amend(ORDER, 11, 4),
        cancel(ORDER, 12, 4),
        trade(ORDER, 13, 1, "H"),
        fact(14, "cancel_final", id="K", cumulative=4),
    ]
    rows = replay(tmp_path, kernel_path, events, 8)
    assert [status(x) for x in rows[5:]] == [
        "incomplete",
        "mixed_fill",
        "stored",
        "fill",
        "unchanged",
        "unchanged",
        "fill",
        "gap",
        "consumed",
        "fill",
        "stored",
    ]
    assert [r["trigger"] for r in rows if "trigger" in r] == [
        ["O8", key] for key in ["F", "G", "H"]
    ]
    assert notice_totals(rows[5:])[2:] == [4, 0, 2, 1]


def test_revoked_reduction_and_post_only_cooldown(tmp_path, kernel_path):
    events = notice_path("post_only")[:7] + [
        fact(6, "gap", market="X"),
        cancel(ORDER, 14, 4),
        revoke(ORDER, 15, action="cancel"),
        cancel(ORDER, 15, 4),
        grant(ORDER, 16, action="cancel", revision=2),
        cancel(ORDER, 16, 4),
    ]
    rows = replay(tmp_path, kernel_path, events, 7)
    assert [status(rows[i]) for i in [8, 10, 12]] == ["cancel_restricted", "revoked", "consumed"]


def test_unconfirmed_session_cannot_lower_position_or_block_another_market(tmp_path, kernel_path):
    other = request("O9", 1, market="Y")
    events = [
        quote(),
        grant(ORDER),
        grant(other),
        quote(market="Y"),
        reserve(ORDER),
        quote(3, 9, session="night"),
        quote(4, 8, session="night", reset=True),
        send(ORDER, 5, source=("night", 8)),
        reserve(other, 6, 1),
        send(other, 7, 2),
        quote(8, 9, session="night", reset=True),
        quote(9, 99, session="day"),
        reserve(ORDER, 10, 3, source=("night", 9)),
    ]
    rows = replay(tmp_path, kernel_path, events, 6)
    assert [status(x) for x in rows[6:12]] == [
        "stale_quote",
        "gap",
        "stored",
        "consumed",
        "stored",
        "retired_session",
    ]
    assert rows[-1]["reserved"] == 6 and rows[-1]["available"] == 0


def test_duplicate_and_conflict_do_not_clear_gap(kernel_path):
    with Kernel(kernel_path) as kernel:
        for change in [fact(3, "gap", market="X"), quote(3, expires=999)]:
            events = [
                quote(),
                grant(ORDER),
                reserve(ORDER),
                change,
                quote(4),
                send(ORDER, 5),
                quote(6, 2),
                send(ORDER, 7, source=("day", 2)),
                quote(8, 2, reset=True),
                send(ORDER, 9, source=("day", 2)),
            ]
            rows = reference(kernel, SETTINGS, events)
            assert [status(rows[i]) for i in [5, 7, 9]] == ["gap", "gap", "consumed"]


def test_read_reuses_only_a_fully_replayed_exact_snapshot(tmp_path, kernel_path, monkeypatch):
    db = tmp_path / "order.db"
    with Journal(db, kernel_path, SETTINGS, create=True) as owner:
        for i, e in enumerate(notice_path("cancel")):
            owner.apply(f"k{i}", e)
    with Journal(db, kernel_path, SETTINGS) as owner:
        calls = []
        exchange = owner._kernel.exchange

        def traced(op, **params):
            calls.append((op, params))
            return exchange(op, **params)

        monkeypatch.setattr(owner._kernel, "exchange", traced)
        a = owner.read()
        a.events[0].clear()
        a.frames[-1]["orders"].clear()
        current = owner.read()
        assert current.events[0]["type"] == "quote" and current.frames[-1]["used"] == 3
        assert current.frames[-1]["orders"][0]["filled"] == 3 and not calls
        owner.apply("late", trade(ORDER, 11, 2, "G"))
        assert len(calls) == 1 and "after" in calls[-1][1]
        assert owner.read().frames[-1]["result"] == "unchanged"
        assert len(calls) == 2 and "after" not in calls[-1][1]
        assert len(owner.read().keys) == len(a.keys) + 1 and len(calls) == 2
        with Journal(db, kernel_path, SETTINGS) as next_owner:
            next_owner.apply("next", fact(12, "inspect"))
        assert owner.read().keys[-1] == "next" and len(calls) == 3
        owner._db.execute("update entries set frame=? where n=1", (encode({}),))
        owner._db.commit()
        with pytest.raises(Failure, match="recovery_required"):
            owner.read()
        assert len(calls) == 4 and owner._checkpoint is None


def test_lost_kernel_cannot_answer_from_a_previous_read(tmp_path, kernel_path):
    with Journal(tmp_path / "journal", kernel_path, SETTINGS, create=True) as owner:
        owner.apply("q", quote())
        assert owner.read().keys == ("q",)
        owner._kernel.close()
        with pytest.raises(Failure, match="kernel_unavailable"):
            owner.read()


def test_fill_during_unacknowledged_cancel_proves_effectiveness(tmp_path, kernel_path):
    events = notice_path("cancel")[:5] + [
        cancel(ORDER, 5, 2),
        trade(ORDER, 6, 1),
        fact(7, "accepted", order="O8", post_only=False),
        fact(8, "accepted", order="O8", post_only=True),
        trade(ORDER, 9, 2, "G"),
        fact(10, "deny", id="K"),
        amend(ORDER, 11, 6),
    ]
    rows = replay(tmp_path, kernel_path, events, 7)
    assert [status(r) for r in rows[5:]] == [
        "consumed",
        "fill",
        "unchanged",
        "conflict",
        "fill",
        "stored",
        "consumed",
    ]
    assert [r["version"] for r in rows[6:9]] == [4, 4, 4]
    assert rows[-1]["used"] == 3 and rows[-1]["reserved"] == 2


@pytest.mark.parametrize(
    "event", [quote(3, 0, reset=True), quote(3, session=""), quote(3, expires=-1)]
)
def test_malformed_or_unselected_inputs_cannot_clear_a_disconnect(kernel_path, event):
    with Kernel(kernel_path) as kernel:
        events = [
            fact(1, "gap", market="X"),
            grant(ORDER),
            quote(2),
            event,
            reserve(ORDER, t=4),
            quote(5, reset=True),
            reserve(ORDER, t=6),
        ]
        rows = reference(kernel, SETTINGS, events)
        assert [status(rows[i]) for i in (3, 4, 5, 6)] == [
            "invalid_quote",
            "gap",
            "stored",
            "stored",
        ]


def test_repeated_reconciliation_reports_identical_frames_without_more_pipe_bytes(
    tmp_path, kernel_path
):
    from scripts.dispatch_view import measure, summary

    pairs = measure(tmp_path, kernel_path, pairs=2)
    original = summary(pairs["full"])
    repeated = summary(pairs["same"])
    assert original["request_bytes"] > 0 and original["response_bytes"] > 0
    assert repeated["request_bytes"] == repeated["response_bytes"] == 0
