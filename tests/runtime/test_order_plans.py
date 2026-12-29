"""Compare independent proposals, including fill permutations and stale revisions."""

from contextlib import closing
from copy import deepcopy
import sqlite3
import itertools

import pytest

from qmtl import Failure, Session
from scripts.dispatch_cases import case
from scripts.order_checks import exercise

DATA, WANT = case("order_plans")
NOW = DATA["snapshot"]
AFTER = NOW | DATA["partial"]
EMPTY = NOW | {"open": []}
INTENT = DATA["intents"]
ORDER = NOW["open"][0]


def read(engine, intent, snapshot=NOW):
    value = INTENT[intent] if isinstance(intent, str) else intent
    return engine("orderPlan", snapshot=snapshot, intent=value)


def test_both_sides_and_truncation(engine):
    for key in ("long", "limit"):
        assert read(engine, key) == WANT[key]
    for key in ("flat", "weight", "short"):
        assert read(engine, key, EMPTY) == WANT[key]
        assert read(engine, key)["plan"] == WANT["conflict"]
    assert read(engine, "long", AFTER) == WANT["long"]
    assert read(engine, INTENT["limit"] | {"filled": 1}, AFTER) == WANT["limit"]
    done = INTENT["limit"] | {"filled": 5}
    assert read(engine, done, EMPTY) == WANT["keep"]
    assert read(engine, done)["plan"] == WANT["conflict"]
    for side, sign in (("buy", 1), ("sell", -1)):
        terms = [side, 4, 200, "ordinary"]
        for held, outstanding in itertools.product((-3, 0, 4), (1, 2, 5)):
            target = {"kind": "target", "lots": held + sign * (outstanding + 2)}
            for fill in range(outstanding + 1):
                orders = [dict(ORDER, id=f"s{i}", lots=1, terms=terms) for i in range(outstanding - fill)]
                snapshot = dict(NOW, held=held + fill * sign, open=orders,
                                position_fill=fill, orders_fill=fill)
                result = read(engine, target, snapshot)
                assert result == {"target": target["lots"], "plan": {"kind": "delta", "side": side, "lots": 2}}
                direct = dict(INTENT["limit"], lots=outstanding + 2, terms=terms, filled=fill)
                assert read(engine, direct, snapshot)["plan"] == result["plan"]
                for mismatched in ("position_fill", "orders_fill"):
                    assert read(engine, target, snapshot | {mismatched: fill + 1})["plan"] == WANT["mixed"]


def test_slot_set_reconciliation(engine):
    assert read(engine, "same") == WANT["keep"]
    assert read(engine, "two", AFTER) == WANT["two_after_fill"]
    for key in ("change", "empty", "withdraw"):
        assert read(engine, key) == WANT["cancel"]
    assert read(engine, "untouched") == WANT["keep"]
    assert read(engine, "withdraw", EMPTY) == WANT["keep"]
    for flags in ([False, True], [True, False], [False, False]):
        assert read(engine, "same", AFTER | {"supplement": flags}) == WANT["cancel"]
    doubled = dict(NOW, open=[dict(ORDER, id="b"), ORDER])
    assert read(engine, "same", doubled)["plan"]["changes"] == [
        {"slot": "near", "kind": "cancel", "orders": ["a", "b"]}
    ]
    for status, reason in (("unknown", "unknown"), ("cancel_pending", "pending")):
        pending = dict(NOW, open=[dict(ORDER, state=status)])
        for key in ("long", "limit", "two", "withdraw"):
            assert read(engine, key, pending)["plan"] == WANT[reason]
        assert read(engine, "untouched", pending) == WANT["keep"]
    assert read(engine, "long", NOW | {"at": 200})["plan"] == {"kind": "reconcile", "reason": "expiry_pending"}
    assert read(engine, "limit", NOW | {"open": [dict(ORDER, terms=["buy", 5, 200, "ordinary"])]})[
        "plan"
    ] == WANT["conflict"]


@pytest.mark.parametrize("snapshot,intent,error", [
    (NOW, {"kind": "market"}, WANT["unsupported"]),
    (NOW, INTENT["weight"] | {"bps": -10001}, "invalid_size"),
    (NOW, INTENT["weight"] | {"cash_per_tick_lot": 0}, "invalid_size"),
    (NOW, INTENT["weight"] | {"rounding": "nearest"}, WANT["unsupported"]),
    (NOW, INTENT["limit"] | {"lots": 0}, "invalid_size"),
    (NOW, INTENT["limit"] | {"filled": 6}, "invalid_fill"),
    (NOW, INTENT["limit"] | {"terms": ["buy", 0, 101, "ordinary"]}, "invalid_order"),
    (NOW, INTENT["limit"] | {"terms": ["buy", 4, 100, "ordinary"]}, "invalid_time"),
    (NOW, INTENT["limit"] | {"terms": ["buy", 4, 101, "ioc"]}, WANT["unsupported"]),
    (NOW | {"open": [ORDER, ORDER]}, "long", "duplicate_order"),
    (NOW | {"slots": ["near", "near"]}, "long", WANT["duplicate"]),
    (NOW | {"slots": ["far"]}, "long", "wrong_scope"),
    (NOW | {"slots": ["near", *map(str, range(64))]}, "long", "invalid_size"),
    (NOW | {"versions": [1, 1, 1, 1, 1, 1, 0, 1]}, "long", "invalid_input"),
    (NOW | {"open": [dict(ORDER, lots=0)]}, "long", "invalid_size"),
    (NOW | {"held": -1}, {"kind": "target", "lots": 2**63 - 1}, "overflow"),
    (NOW, {"kind": "target", "lots": True}, "invalid_input"),
    (NOW, INTENT["empty"] | {"entries": [["near"], ["near"]]}, WANT["duplicate"]),
    (NOW, INTENT["empty"] | {"entries": [["unknown"]]}, "wrong_scope"),
    (NOW, INTENT["long"] | {"reserve": True}, "unsupported_schema"),
])
def test_refused_before_planning(engine, snapshot, intent, error):
    with pytest.raises(Failure) as exc:
        read(engine, intent, snapshot)
    assert exc.value.code == error


def test_maximum_changes_and_no_implicit_commit(engine):
    slots = [str(i) for i in range(64)]
    additions = [[s, ["sell", 9, 200, "ordinary"], 1] for s in reversed(slots)]
    cut = EMPTY | {"slots": slots}
    intent = INTENT["empty"] | {"entries": additions}
    before = read(engine, intent, cut)
    assert before["plan"]["changes"] == [{"slot": s, "kind": "open", "lots": 1} for s in sorted(slots)]
    assert read(engine, intent, cut) == before
    assert read(engine, "empty", cut) == WANT["keep"]


def test_public_preview_and_revocation(world, tmp_path):
    owner, _ = world
    with Session.connect(tmp_path / "profile.json") as session:
        class Client:
            @staticmethod
            def call(op, *, expect=None, **params):
                assert op == "preview_orders"
                if expect is None:
                    return session.preview_orders(**params)
                with pytest.raises(Failure) as exc:
                    session.preview_orders(**params)
                assert exc.value.code == expect

        exercise(Client, session.ready())
        with closing(sqlite3.connect(owner.data / "gateway/state.sqlite")) as db:
            assert db.execute("select count(*) from acceptance").fetchone() == (0,)
        previous = session.preview_orders(NOW, INTENT["long"])["binding"]
        other = deepcopy(NOW)
        other["scope"][-1] = "Y"
        for cut, intent in ((other, "long"), (AFTER, "long"), (NOW, "short")):
            Client.call("preview_orders", snapshot=cut, intent=INTENT[intent], previous=previous, expect="stale_plan")
        owner.operate("world", {"op": "permission", "subject": "researcher", "read": False})
        Client.call("preview_orders", snapshot=NOW, intent=INTENT["long"], expect="read_revoked")


def test_one_cut_for_the_whole_edit(engine):
    """Hold every input fixed. Compare with one partial edit per slot on that cut."""
    for snapshot, entries in [
        (AFTER, INTENT["two"]["entries"]),
        (dict(EMPTY, slots=[str(i) for i in range(64)]),
         [[str(i), ["buy", 4, 200, "ordinary"], 1] for i in range(64)]),
    ]:
        def exchange(updates):
            return engine.exchange("orderPlan", snapshot=snapshot,
                                   intent={"kind": "quotes", "mode": "partial", "entries": updates})

        def size(reply):
            return reply.request_bytes + 1 + reply.response_bytes

        separate = [exchange([entry]) for entry in entries]
        batch = exchange(entries)
        original = [change for row in separate for change in row.value["plan"]["changes"]]
        assert sorted(original, key=lambda change: change["slot"]) == batch.value["plan"]["changes"]
        assert size(batch) < sum(map(size, separate))
        print(f'{len(entries)} edits: {sum(map(size, separate))} -> {size(batch)} bytes')


def test_reject_unsafe_or_unbound_edits():
    from qmtl.order_preview import matches
    from qmtl_runtime.recording import fingerprint

    intent = INTENT["empty"]
    binding = fingerprint([NOW, intent])
    proposal = WANT["cancel"] | {"binding": binding}
    assert matches(proposal, NOW, intent, binding)
    assert not matches(proposal, NOW, intent, "changed")
    for edit in (
        {"kind": "cancel", "slot": "near", "orders": ["other"]},
        {"kind": "supplement", "slot": "near", "lots": 0},
        {"kind": "open", "slot": "absent", "lots": 1},
    ):
        modified = proposal | {"plan": {"kind": "quotes", "changes": [edit]}}
        assert not matches(modified, NOW, intent, None)
    assert not matches(proposal | {"plan": {"kind": "keep", "issued": True}}, NOW, intent, None)


def test_reconciliation_priority_does_not_depend_on_order(engine):
    expired = dict(ORDER, id="late", terms=["buy", 4, 100, "ordinary"])
    cancelling = dict(ORDER, id="cancel", state="cancel_pending")
    unknown = dict(ORDER, id="uncertain", state="unknown")
    for orders, reason in (
        ([expired, cancelling], WANT["pending"]),
        ([expired, cancelling, unknown], WANT["unknown"]),
    ):
        for permutation in itertools.permutations(orders):
            snapshot = dict(NOW, open=permutation)
            assert read(engine, "two", snapshot)["plan"] == reason
            assert read(engine, "two", snapshot | {"orders_fill": 0})["plan"] == WANT["mixed"]
