"""Reconcile run-local postings with the recording account's reservation keys."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .transport import identifier, natural

# Units of the institutional recording exercise.
OPENING_LOTS = 1
MAX_LOTS = 12
PRICE_SCALE = 100
FEE = 10
COMMANDS = frozenset(("new", "cancel", "amend"))


def covers_simulation(maximum: int, rows: list) -> bool:
    """The approval covers the whole trial, including orders no longer outstanding."""
    if not rows or not OPENING_LOTS <= maximum <= MAX_LOTS:
        return False
    capacity = maximum - OPENING_LOTS
    return all(natural(row["used"]) + natural(row["reserved"]) <= capacity for row in rows)


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("inconsistent recorded obligation")


def _positive(value: int) -> int:
    _require(natural(value) > 0)
    return value


@dataclass(frozen=True, slots=True)
class _Reservation:
    run: str
    order: str
    price: int
    # A full fill leaves zero. Only a final cancellation consumes the notice.
    remaining: int | None
    filled: int = 0

    def fill(self, lots: int) -> _Reservation:
        if self.remaining is None or not 0 < lots <= self.remaining:
            raise ValueError("fill outside reservation")
        return replace(self, remaining=self.remaining - lots, filled=self.filled + lots)

    def release(self, cumulative: int) -> _Reservation:
        _require(self.remaining is not None and self.filled == cumulative)
        return replace(self, remaining=None)


def _postings(posted):
    for frame, action, *values in posted:
        natural(frame)
        match action, values:
            case "mark", [price]:
                _positive(price)
                continue
            case "new", [_, price, lots]:
                fields = (_positive(price) * PRICE_SCALE, _positive(lots))
            case "amend", [_, order, price]:
                fields = (identifier(order), _positive(price) * PRICE_SCALE)
            case "fill", [_, order, lots]:
                fields = (identifier(order), _positive(lots))
            case "cancel", [_, order]:
                fields = (identifier(order),)
            case "released", [_, cumulative]:
                fields = (natural(cumulative),)
            case _:
                raise ValueError("invalid posting")
        yield (frame, action, identifier(values[0])), fields


def _reconcile(run: str, members: dict, links: list, posted):
    """Use the local posting to recover the cancel target, absent from ledger requests."""
    orders, keys, cancellations = {}, {}, {}
    commands, fills, events = set(), set(), set()
    records = _postings(posted)
    for link in links:
        owner = identifier(link["run"])
        slot = members[owner]
        action, ref = link["action"], identifier(link["reference"])
        _require(link["slot"] == slot)
        if action in COMMANDS:
            _require((owner, ref) not in commands)
            commands.add((owner, ref))
        fields = None
        local = owner == run
        if local:
            header, fields = next(records, (None, None))
            _require(header == (natural(link["frame"]), action, ref))

        entries = link["entries"]
        _require(isinstance(entries, list))
        for entry in entries:
            event = identifier(entry[1])
            _require(event not in events)
            events.add(event)
        match action, entries:
            case "new", [["reserve", key, "buy", [[assigned, lots]], price, unit]]:
                _require(assigned == slot and natural(unit) == FEE)
                price, lots = _positive(price), _positive(lots)
                _require(not local or fields == (price, lots))
                orders[key] = _Reservation(owner, ref, price, lots)
                if local:
                    keys[ref] = key
            case "cancel", []:
                # There is no ledger entry until the cancellation is confirmed.
                cancellations[owner, ref] = keys[fields[0]] if local else None
            case "amend", [["amend", _, key, price]]:
                order = orders[key]
                _require(order.run == owner and bool(order.remaining))
                price = _positive(price)
                _require(not local or fields == (order.order, price))
                orders[key] = replace(order, price=price)
            case "fill", [["fill", receipt, key, lots, price, cost], ["settle", _, settled]]:
                order = orders[key]
                # A fill name belongs to its order. The reservation key identifies
                # the order even when another run uses the same local names.
                _require((key, ref) not in fills)
                fills.add((key, ref))
                _require(order.run == owner and receipt == settled and natural(price) == order.price)
                _require(natural(cost) == _positive(lots) * FEE)
                _require(not local or fields == (order.order, lots))
                orders[key] = order.fill(lots)
            case "released", [["cancel", _, key, cumulative]]:
                order = orders[key]
                target = cancellations.pop((owner, ref))
                _require(order.run == owner and (not local or (target == key and fields == (cumulative,))))
                orders[key] = order.release(natural(cumulative))
            case _:
                raise ValueError("invalid ledger link")
    _require(next(records, None) is None)
    return orders, set(cancellations.values())


def obligations(binding: dict, account: dict, posted, decision: dict | None = None) -> dict | None:
    run, slot = identifier(binding["run"]), identifier(binding["slot"])
    _require(isinstance(account["members"], list) and isinstance(account["links"], list))
    members = {identifier(m["run"]): identifier(m["slot"]) for m in account["members"]}
    allocation = account["allocation"]
    charges = allocation["by_slot"]
    _require(len(members) == len(account["members"]) == len(charges))
    slots = set(members.values())
    _require(slots == charges.keys() and isinstance(account["opening"], list))
    for owner, lots, basis in account["opening"]:
        slots.remove(identifier(owner))
        _require(natural(lots) == OPENING_LOTS and natural(basis) > 0)
    _require(not slots)
    total = sum(natural(n) for n in charges.values())
    _require(total == natural(allocation["charged"]) and total + natural(allocation["available"]) == MAX_LOTS)
    if run not in members:
        _require(not any(True for _ in posted))
        return None
    _require(members[run] == slot)
    owned = OPENING_LOTS
    orders, closing = _reconcile(run, members, account["links"], posted)
    ledger = account["ledger"]
    balances = ledger["outstanding"]
    _require(isinstance(balances, dict))
    pending, outstanding = [], 0
    for key, order in orders.items():
        if order.remaining:
            _require(natural(balances[key]) == order.remaining)
            outstanding += 1
            if order.run == run:
                pending.append([order.order, order.remaining, key in closing])
        if order.run == run:
            owned += order.filled
    _require(len(balances) == outstanding)
    if "by_owner" in ledger:
        _require(natural(ledger["by_owner"][slot][0]) == owned)
    charge = charges[slot]
    used = owned + sum(n for _, n, _ in pending)
    _require(charge >= used)
    if decision is not None:
        returned = decision["goal"] == "stop" and decision["phase"] == "reconciled"
        _require(charge == (used if returned else natural(decision["maximum"])))
    return dict(charged=charge, owned=owned, orders=pending)
