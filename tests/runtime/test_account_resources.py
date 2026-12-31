"""Independent funded spot controls on the recording account and adapter."""

from itertools import permutations, product

import pytest

from qmtl_runtime.dispatch import Journal, command_record, recoverable
from qmtl_runtime.dispatch_gate import Intent, Lane
from qmtl_runtime.dispatch_mock import Recorder, Skipped, reconcile
from qmtl_runtime.dispatch_pool import Link, Pool
from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import (
    amend, cancel, case, config, cut, fact, grant, prepared, quote, record,
    reference, reserve, revoke, send, trade,
)

DATA, WANT = case("account_resources")
BUY, SECOND, SELL = (DATA[k] for k in ("buy", "second", "sell"))
ACCOUNT = config(DATA["limit"]) | {"resources": DATA["resources"]}
GRANTS = [quote(), quote(market="Y"), grant(BUY), grant(BUY, action="cancel"),
          grant(SELL), grant(SELL, action="cancel")]


def fill(t, key="purchases"):
    order, ident, size, price, fee = DATA[key]
    return fact(t, "trade", order=order, id=ident, size=size, price=price, fee=fee)


def settle(t, key="purchases"):
    order, ident = DATA[key][:2]
    return fact(t, "settle", order=order, id=ident)


def observe(engine, *steps, account=ACCOUNT):
    return reference(engine, account, [*GRANTS, *steps])[len(GRANTS):]


def compare(frame, stage):
    resources = frame["resources"]
    facts = resources["inventory"] | {
        "cash": resources["cash"],
        "risk": [frame[key] for key in ("used", "reserved", "available")],
    }
    for key, value in WANT[stage].items():
        assert facts[key] == value, (stage, key, frame)


def test_cancel_during_fills_transfer_and_immutable_ledger_restart(engine, kernel_path, tmp_path):
    events = [
        reserve(BUY), send(BUY), reserve(SECOND, 5, 2), reserve(SELL, 5, 2),
        send(SELL, 6, 3), cancel(BUY, 7, 4), fill(8), fill(9),
        cancel(SELL, 10, 6, k="Z"), fill(11, "sales"),
        fact(12, "cancel_final", id="K", cumulative=1),
        fact(13, "cancel_final", id="K", cumulative=2),
        fact(14, "cancel_final", id="Z", cumulative=1),
        fact(14, "transfer", epoch=1), settle(15), settle(16), settle(17, "sales"),
        fill(18), fact(19, "ack", id=BUY["id"]),
    ]
    rows = observe(engine, *events)
    assert rows[2]["reason"] == WANT["cash_block"]
    assert rows[10]["reason"] == "recovery_required"
    groups = [("reserved", 3), ("both", 3), ("bought", 3), ("sold", 2), ("cancelled_buy", 1),
              ("cancelled_sell", 2), ("settled_buy", 2), ("settled_both", 3)]
    stages = [name for name, count in groups for _ in range(count)]
    for row, name in zip(rows, stages, strict=True):
        compare(row, name)
    assert [r["trigger"] for r in rows if "trigger" in r] == [DATA[k][:2] for k in ("purchases", "sales")]
    assert rows[1]["command"]["side"] == "buy"
    assert rows[4]["command"]["side"] == "sell"
    assert rows[9]["resources"]["unsettled"] == [DATA[k][:2] for k in ("purchases", "sales")]
    assert rows[-1]["resources"]["positions"] == [[BUY["scope"], 2], [SELL["scope"], -1]]
    assert not rows[-1]["resources"]["unsettled"] and rows[-1]["epoch"] == 2
    assert [rows[i]["version"] for i in (6, 7, 14, 15, 16, 17, 18)] == [6, 6, 12, 12, 13, 13, 13]
    path = tmp_path / "account"
    with Journal(path, kernel_path, ACCOUNT, create=True) as journal:
        record(journal, [*GRANTS, *events[:10]])
    with Journal(path, kernel_path, ACCOUNT) as journal:
        prefix = journal.read().frames[-1]
        assert recoverable(prefix)["resources"] == rows[9]["resources"]
        record(journal, events[10:], 1 + len(GRANTS) + 10)
        assert list(journal.read().frames[len(GRANTS):]) == rows
        repeated = journal.apply(f"e{len(GRANTS)+2}", events[1])
        assert repeated.duplicate and repeated.outbound is None
    with pytest.raises(Failure, match="recovery_required"):
        Journal(path, kernel_path, ACCOUNT | {"resources": DATA["resources"] | {"cash": 999}})


def test_account_reservations_are_atomic_and_ordered_across_markets(engine):
    for first, other in permutations((BUY, SECOND)):
        rows = observe(engine, reserve(first), reserve(other), reserve(other, 3, 1),
                       reserve(first, 4), reserve(first | {"side": "sell"}, 5))
        assert rows[0]["result"] == "stored"
        assert [r.get("reason", r["result"]) for r in rows[1:]] == [
            "reservation_conflict", WANT["cash_block"], "unchanged", "request_conflict"
        ]
        assert all(r["version"] == 1 and r["resources"] == rows[0]["resources"] for r in rows)
    for units, risk, reason in [(3, 12, "stock_block"), (2, 1, "lots_block")]:
        row, = observe(engine, reserve(SELL | {"quantity": units}), account=ACCOUNT | {"limit": risk})
        assert row["reason"] == WANT[reason]
        assert row["resources"]["cash"] == [100, 0, 0, 0, 100]
        assert row["resources"]["inventory"]["Y"] == [2, 0, 0, 0, 2] and row["version"] == 0
    for actor, stock in ((BUY, 78), (SELL, 2)):
        depletion = ACCOUNT | {"resources": DATA["resources"] | {"cash": stock - 1}}
        assert observe(engine, reserve(actor), account=depletion)[0]["reason"] == WANT["cash_block"]
    assert observe(engine, reserve(SELL), account=config())[0]["reason"] == "invalid_resources"


def test_reprice_reserves_the_maximum_before_consumption_and_releases_only_at_resolution(engine):
    start = [reserve(BUY), send(BUY), fact(5, "ack", id=BUY["id"])]
    rows = observe(engine, *start, amend(BUY, 6, 3, price=16), amend(BUY, 7, 3, price=15),
                   fill(8), fact(9, "deny", id="M"), amend(BUY, 10, 6, k="lower", price=10),
                   fact(11, "amend_final", id="lower"))
    assert rows[3]["reason"] == WANT["cash_block"] and rows[3]["version"] == 3
    assert [r["resources"]["cash"][1] for r in rows[3:]] == [78, 96, 64, 52, 52, 44]
    assert [r["orders"][0]["price"] for r in rows[-3:]] == [12, 12, 10]
    profile = ACCOUNT | {"rules": [DATA["new_cancel_only"], ACCOUNT["rules"][1]]}
    blocked, cancelled = observe(engine, *start, amend(BUY, 6, 3), cancel(BUY, 7, 3), account=profile)[-2:]
    assert blocked["reason"] == WANT["amend_block"] and blocked["version"] == 3
    assert command_record(blocked) is None and cancelled["command"]["action"] == "cancel"
    compare(blocked, "reserved")
    compare(cancelled, "reserved")


def resolve(at, key="purchases", *, known=True, epoch=1):
    order, ident, *terms = DATA[key]
    return fact(at, "reconcile_trade", order=order, id=ident, fill=terms if known else None,
                cut=cut(epoch=epoch))


def test_fills_need_bound_price_fee_and_exact_attribution_before_settlement(engine):
    for order, key, worse in ((BUY, "purchases", 13), (SELL, "sales", 9)):
        event = fill(6, key)
        opening = [reserve(order), send(order)]
        assert observe(engine, *opening, settle(5, key))[-1]["reason"] == "recovery_required"
        for invalid in (trade(order, 5), event | {"fee": 3}, event | {"price": worse}):
            denied = observe(engine, *opening, invalid)[-1]
            assert denied["reason"] in {"invalid_fill", "recovery_required"}
            assert denied["resources"]["disputed"] == [[order["id"], invalid["id"]]]
            assert denied["used"] == 0 and denied["reserved"] == order["quantity"]
        rows = observe(engine, *opening, event, event | {"fee": 0}, settle(8, key),
                       grant(order, 9, "reconcile"), resolve(10, key, known=False),
                       resolve(11, key), settle(12, key), settle(13, key))
        assert [row.get("reason", row["result"]) for row in rows[2:]] == [
            "fill", "conflict", WANT["freeze"], "stored", "conflict", "stored", "stored", "unchanged"
        ]
        assert [r["version"] for r in rows[2:]] == [3, 4, 4, 4, 4, 5, 6, 6]
        assert rows[2]["resources"] == rows[7]["resources"]
        assert rows[-1]["resources"] == rows[-2]["resources"]


@pytest.mark.parametrize("known", [True, False])
def test_disputed_fill_survives_handoff_without_releasing_to_another_world(kernel_path, tmp_path, known):
    path = tmp_path / "frozen"
    denied = fill(5, "disputed")
    early = fact(7, "cancel_final", id="K", cumulative=0)
    with Journal(path, kernel_path, ACCOUNT, create=True) as owner:
        first = record(owner, [*GRANTS, reserve(BUY), send(BUY), denied,
                               cancel(BUY, 6, 3), early, reserve(SECOND, 8, 4),
                               resolve(9), fact(10, "transfer", epoch=1)])[-6:]
        assert first[0].frame["reason"] == "recovery_required"
        assert first[1].frame["command"]["action"] == "cancel"
        assert all(first[i].frame["reason"] == WANT["freeze"] for i in (2, 3))
        assert first[4].frame["result"] == "blocked"
        for item in first:
            compare(item.frame, "reserved")
            assert item.frame["resources"]["disputed"] == WANT["pending"]
    with Journal(path, kernel_path, ACCOUNT) as owner:
        assert owner.read().frames[-1]["resources"]["disputed"] == WANT["pending"]
        owner.apply("grant", grant(BUY, 11, "reconcile", epoch=2))
        assert owner.apply("old", resolve(12)).frame["result"] == "blocked"
        again = owner.apply("same", fill(12)).frame
        assert again["reason"] == WANT["freeze"] and again["version"] == 5
        fixed = owner.apply("confirm", resolve(13, known=known, epoch=2)).frame
        assert fixed["result"] == ("fill" if known else "stored")
        assert fixed["used"] == (2 if known else 0) and fixed["reserved"] + fixed["used"] == 6
        assert fixed["resources"]["disputed"] == []
        final = owner.apply("cancelled", early | dict(at=14, cumulative=fixed["used"])).frame
        assert final["reserved"] == 0 and final["resources"]["cash"][-1] == (77 if known else 100)
        issued = owner.apply("repeat", resolve(15, known=known, epoch=2))
        assert issued.frame["reason"] == "not_disputed" and issued.outbound is None


@pytest.mark.parametrize("side", ["inventory", "orders"])
def test_incomplete_fill_cannot_release_resources_after_restart(tmp_path, kernel_path, side):
    path = tmp_path / "journal"
    entry = fill(7) | dict(type="stage", side=side)
    with Journal(path, kernel_path, ACCOUNT, create=True) as owner:
        row = record(owner, [*prepared(BUY), send(BUY), entry])[-1].frame
        assert row["mixed"]
        compare(row, "reserved")
    with Journal(path, kernel_path, ACCOUNT) as owner:
        assert owner.apply("early", settle(8)).frame["reason"] == "mixed_fill"
        final = owner.apply("finish", fact(9, "finish", order=BUY["id"], id=entry["id"])).frame
        assert final["result"] == "fill"
        assert final["resources"]["cash"] == [100, 52, 23, 0, 25]
        assert owner.apply("repeat", fill(10)).frame["version"] == final["version"]


@pytest.mark.parametrize("side", ["inventory", "orders"])
def test_notices_between_fill_owners_survive_replay_until_reconciled(tmp_path, kernel_path, side):
    path = tmp_path / "mixed"
    started = fill(5) | dict(type="stage", side=side)
    evidence, expected = DATA["during_commit"], WANT["during_commit"]
    order, extra, *terms = evidence["additional"]
    changed = fill(7) | {"fee": evidence["conflict"][-1]}
    later = fact(8, "trade", order=order, id=extra, size=terms[0], price=terms[1], fee=terms[2])
    with Journal(path, kernel_path, ACCOUNT, create=True) as owner:
        rows = record(owner, [*GRANTS, reserve(BUY), send(BUY), started, fill(6), changed,
                              changed | dict(type="stage", side=side), later])
        same, conflict, repeated, additional = [item.frame for item in rows[-4:]]
        assert all(frame["mixed"] and frame["reason"] == "mixed_fill"
                   for frame in (same, conflict, repeated, additional))
        assert same["resources"]["disputed"] == []
        assert conflict["resources"]["disputed"] == WANT["pending"]
        assert conflict["version"] == repeated["version"]
        assert additional["resources"]["disputed"] == expected["pending"]
        compare(additional, "reserved")
    with Journal(path, kernel_path, ACCOUNT) as owner:
        finished = owner.apply("finish", fact(9, "finish", order=order, id=started["id"])).frame
        assert finished["trigger"] == DATA["purchases"][:2]
        assert finished["resources"]["cash"] == expected["confirmed_cash"]
        assert finished["resources"]["disputed"] == expected["pending"]
        assert owner.apply("early", settle(10)).frame["reason"] == WANT["freeze"]
        assert owner.apply("block", reserve(SECOND, 11, finished["version"])).frame["reason"] == WANT["freeze"]
        owner.apply("authority", grant(BUY, 12, "reconcile"))
        repeated = owner.apply("same", resolve(13)).frame
        assert "trigger" not in repeated and repeated["resources"]["disputed"] == [[order, extra]]
        assert owner.apply("wait", settle(14)).frame["reason"] == WANT["freeze"]
        confirmed = fact(15, "reconcile_trade", order=order, id=extra, fill=terms, cut=cut())
        second = owner.apply("second", confirmed).frame
        assert second["trigger"] == [order, extra]
        assert second["resources"]["cash"] == expected["second_cash"]
        assert not second["resources"]["disputed"]
        assert owner.apply("settled", settle(16)).frame["result"] == "stored"


def test_gross_limit_shrink_revocation_expiry_and_owner_change_do_not_book_a_fill(engine):
    stale, allowed = observe(engine, reserve(BUY), revoke(BUY, 3, revision=2), send(BUY))[-2:]
    assert stale["reason"] == "stale_policy"
    assert allowed["result"] == "consumed" and allowed["used"] == 0
    for change, attempt in [
        (revoke(BUY, 3, revision=1), send(BUY)),
        (fact(3, "inspect"), send(BUY, deadline=3)),
        (fact(3, "transfer", epoch=1), send(BUY, version=2)),
        (fact(3, "limit", size=2), send(BUY, version=2)),
    ]:
        epoch = 2 if change["type"] == "transfer" else 1
        reserved, cut, block, release = observe(engine, reserve(BUY), change, attempt,
                                                fact(6, "release", epoch=epoch, order=BUY["id"]))
        assert block["result"] == "blocked" and "command" not in block
        assert reserved["resources"] == cut["resources"] == block["resources"]
        if change["type"] == "limit":
            assert block["available"] == -4
        assert release["resources"]["cash"] == [100, 0, 0, 0, 100]
        assert not any(row["used"] for row in (reserved, cut, block, release))


def test_only_settled_proceeds_and_inventory_are_available_to_following_orders(engine):
    only = ACCOUNT | {"resources": DATA["resources"] | {"cash": 12}}
    small_buy = SECOND | {"quantity": 1}
    rows = observe(engine, reserve(SELL), send(SELL), fill(6, "sales"),
                   reserve(small_buy, 7, 3), settle(8, "sales"), reserve(small_buy, 9, 4), account=only)
    assert rows[3]["reason"] == WANT["cash_block"] and rows[-1]["result"] == "stored"
    offer = BUY | {"id": "sellX", "quantity": 4, "side": "sell"}
    rows = observe(engine, reserve(BUY), send(BUY), fill(6), reserve(offer, 7, 3),
                   settle(8), reserve(offer, 9, 4))
    assert rows[3]["reason"] == WANT["stock_block"] and rows[-1]["result"] == "stored"


def test_reservation_boundaries_and_signed_deltas(engine):
    # Independent full-account arithmetic for price improvement and fees.
    for side, quantity, unit, fee in product(("buy", "sell"), (1, 2), (1, 5, 10), (0, 1)):
        request = (BUY if side == "buy" else SELL) | dict(price=unit, quantity=quantity)
        price = max(1, unit - 1) if side == "buy" else unit + 1
        event = trade(request, 5, quantity) | dict(price=price, fee=quantity * fee)
        booked, _, applied, paid = observe(
            engine, reserve(request), send(request), event,
            fact(6, "settle", order=request["id"], id=event["id"])
        )
        sign = 1 if side == "buy" else -1
        expected = (unit + 1) * quantity if sign == 1 else quantity
        assert booked["resources"]["cash"][1] == expected
        assert applied["resources"]["positions"] == [[request["scope"], sign * quantity]]
        assert paid["resources"]["cash"][0] == 100 - quantity * (fee + sign * price)
        market = request["scope"][-1]
        old = dict(DATA["resources"]["inventory"])[market]
        assert paid["resources"]["inventory"][market] == [old + sign * quantity, 0, 0, 0, old + sign * quantity]


def test_a_partial_sale_write_is_not_a_fill_or_permission_to_reissue(tmp_path, kernel_path):
    event = send(SELL, deadline=123)
    order = Intent.request("issue", **{k: event[k] for k in ("command", "cut", "version")})
    pool = Pool.open(1, (Link("open", Lane.NEW, 1), Link("cancel", Lane.CANCEL, 1)))
    path = tmp_path / "owner"
    clocks = iter([120, 121, 122, 124])
    with Journal(path, kernel_path, ACCOUNT, create=True) as owner, Recorder(pool, lambda: next(clocks, 124)) as peer:
        record(owner, prepared(SELL))
        written = peer.send(owner, peer.prepare(order, 125).slot, chunk=12)
        assert written.written == 12 and written.error == "deadline_exceeded"
        state = owner.read().frames[-1]
        assert state["used"] == 0 and state["resources"]["inventory"]["Y"][1] == 2
        assert recoverable(state)["action"] == "reconcile"
    with Journal(path, kernel_path, ACCOUNT) as owner, Recorder(pool, lambda: 122) as peer:
        assert peer.send(owner, peer.prepare(order, 125).slot) == Skipped("consumed", True)
        assert len(owner.read().issued) == 1
        verify = fact(125, "check", scope=SELL["scope"], purpose=["query", None], cut=cut())
        assert owner.apply("denied", verify).frame["result"] == "blocked"
        owner.apply("grant", grant(SELL, 126, "query"))
        assert owner.apply("query", verify | {"at": 127}).frame["result"] == "stored"
        late = reconcile(owner, written.issued, "fill", fill(128, "sales")).frame
        assert late["used"] == 1 and late["resources"]["inventory"]["Y"] == [2, 1, 1, 0, 0]
        assert reconcile(owner, written.issued, "duplicate", fill(129, "sales")).frame["result"] == "unchanged"
        assert reconcile(owner, written.issued, "settle", settle(130, "sales")).frame["result"] == "stored"


def test_reject_malformed_resource_specification_and_side(engine):
    for invalid in (None, {"inventory": [["X", 2], ["X", 4]]}, {"fee_per_lot": -1}, {"cash": -1}):
        config_ = ACCOUNT | {"resources": None if invalid is None else DATA["resources"] | invalid}
        with pytest.raises(Failure):
            observe(engine, reserve(BUY), account=config_)
    for value in (None, "hold", True, 0):
        with pytest.raises(Failure):
            observe(engine, reserve(BUY | {"side": value}))
    with pytest.raises(Failure):
        observe(engine, reserve(BUY), send(BUY), trade(BUY, 5) | {"price": 10})
