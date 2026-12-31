"""Isolated Binance Spot tape replay. No sockets, clock, or order authority."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from decimal import Decimal
from heapq import heappop, heappush

from .market_plan import positive, symbol
from .market_stream import DepthRange, NUMBER, Route, Trade, _text, amount
from .transport import Failure, fields, identifier, natural


def _require(condition: bool):
    if not condition:
        raise Failure("invalid_input", stage="market")


Levels = tuple[tuple[Decimal, Decimal], ...]


def _levels(raw, *, bid: bool, deletions: bool) -> Levels:
    _require(isinstance(raw, list))
    result = {}
    for level in raw:
        _require(isinstance(level, list) and len(level) == 2)
        price = amount(level[0])
        size = level[1]
        _require(price not in result and isinstance(size, str) and NUMBER.fullmatch(size))
        quantity = Decimal(size)
        _require(deletions or quantity > 0)
        result[price] = quantity
    return tuple(sorted(result.items(), reverse=bid))


@dataclass(frozen=True, slots=True)
class _Prices:
    bids: Levels
    asks: Levels

    @property
    def crossed(self):
        return bool(self.bids and self.asks and self.bids[0][0] >= self.asks[0][0])

    def apply(self, change: _Prices) -> _Prices:
        def side(base, update, *, bid):
            if not update:
                return base
            levels = dict(base)
            for price, quantity in update:
                if quantity:
                    levels[price] = quantity
                else:
                    levels.pop(price, None)
            return tuple(sorted(levels.items(), reverse=bid))

        return _Prices(side(self.bids, change.bids, bid=True), side(self.asks, change.asks, bid=False))

    def wire(self):
        def levels(rows):
            return [[_text(p), _text(q)] for p, q in rows]

        return {"bids": levels(self.bids), "asks": levels(self.asks)}


@dataclass(frozen=True, slots=True)
class _Snapshot:
    position: int
    prices: _Prices


@dataclass(frozen=True, slots=True)
class _Delta:
    span: DepthRange
    prices: _Prices


def _message(channel: str, name: str, data) -> Trade | _Snapshot | _Delta:
    if channel == "trade":
        fields(data, {"e", "s", "t", "E", "T", "p", "q", "m"}, {"M"})
        _require(data["s"] == name and type(data.get("M", True)) is bool)
        return Trade.parse(data)
    if isinstance(data, dict) and "lastUpdateId" in data:
        fields(data, {"lastUpdateId", "bids", "asks"})
        levels = _Prices(
            _levels(data["bids"], bid=True, deletions=False),
            _levels(data["asks"], bid=False, deletions=False),
        )
        _require(not levels.crossed)
        return _Snapshot(natural(data["lastUpdateId"]), levels)
    fields(data, {"e", "E", "s", "U", "u", "b", "a"})
    _require(data["e"] == "depthUpdate" and data["s"] == name)
    natural(data["E"])
    span = DepthRange(data["U"], data["u"])
    return _Delta(span, _Prices(
        _levels(data["b"], bid=True, deletions=True),
        _levels(data["a"], bid=False, deletions=True),
    ))


@dataclass(frozen=True, slots=True)
class _Source:
    path: Route
    received: int
    checked: int
    ordinal: int

    def wire(self):
        return [self.path.connection, self.path.generation, self.received, self.checked, self.ordinal]


@dataclass(frozen=True, slots=True)
class _Buffered:
    source: _Source
    change: _Delta


def _start(item: _Buffered) -> int:
    return item.change.span.first


@dataclass(frozen=True, slots=True)
class _Book:
    current: _Snapshot | None = None
    # Before bootstrap use reception order to validate the first snapshot.
    # Afterwards keep the smallest update start first, including during gaps.
    pending: tuple[_Buffered, ...] = ()
    floor: int = 0

    @property
    def gap(self):
        if self.current is None or not self.pending:
            return None
        return [self.current.position + 1, self.pending[0].change.span.first - 1]

    def push(self, payload: _Snapshot | _Delta, source: _Source, capacity: int):
        pending = self.pending
        book = self.current
        if isinstance(payload, _Snapshot):
            if book is not None and payload.position <= book.position:
                return self, "covered", ()
            if payload.position < self.floor or (
                book is None and pending and payload.position < pending[0].change.span.first
            ):
                return self, "snapshot_too_old", ()
            book = payload
            if self.current is None:
                pending = tuple(sorted(pending, key=_start))
        else:
            if book is not None and payload.span.last <= book.position:
                return self, "covered", ()
            position = len(pending) if book is None else bisect_right(pending, payload.span.first, key=_start)
            pending = pending[:position] + (_Buffered(source, payload),) + pending[position:]

        applied = []

        def reset(reason: str):
            # Until a snapshot covers every discarded range, later copies
            # from an older gap cannot lower the recovery threshold.
            highest = max(row.change.span.last for row in pending)
            return _Book(floor=max(self.floor, highest)), reason, tuple(applied)

        if book is not None and pending and _start(pending[0]) <= book.position + 1:
            # Only the original check order breaks ties among eligible ranges.
            # Each range enters once, including after a long missing prefix.
            waiting = list(reversed(pending))
            eligible = []
            while waiting or eligible:
                while waiting and _start(waiting[-1]) <= book.position + 1:
                    row = waiting.pop()
                    heappush(eligible, (row.source.ordinal, row))
                if not eligible:
                    break
                _, first = heappop(eligible)
                if first.change.span.last <= book.position:
                    continue
                prices = book.prices.apply(first.change.prices)
                if prices.crossed:
                    return reset("crossed")
                book = _Snapshot(first.change.span.last, prices)
                applied.append(first)
            pending = tuple(x for x in pending if x.change.span.last > book.position)

        if len(pending) > capacity:
            return reset("overflow")
        result = _Book(book, pending, self.floor)
        if book is None:
            return result, "snapshot_required", ()
        return result, "gap" if pending else "applied", tuple(applied)


def _key(message):
    if isinstance(message, Trade):
        return message.trade_id
    if isinstance(message, _Delta):
        return message.span
    return ("snapshot", message.position)


def _select(channel, name, source, raw, generations, seen):
    path = source.path
    if path.generation < generations.get(path.connection, 0):
        return "retired", None
    try:
        data = _message(channel, name, raw)
    except Failure:
        return "invalid", None
    prior = seen.get(_key(data))
    if prior is None:
        return data, None
    if prior[0] == data:
        return "duplicate", None
    return "conflict", prior[1].ordinal


def _copies(rows):
    checked = 0
    for ordinal, row in enumerate(rows, 1):
        _require(isinstance(row, list) and len(row) == 5)
        connection, generation, at, now, raw = row
        path = Route(connection, generation)
        _require(natural(at) <= natural(now) and checked <= now)
        checked = now
        source = _Source(path, at, now, ordinal)
        yield source, raw


def replay(tape: dict) -> dict:
    """Consume one bounded tape, ordered exactly as it was checked by the owner."""
    fields(tape, {"symbol", "session", "capacity", "channel", "rows"})
    channel = identifier(tape["channel"])
    if channel not in ("trade", "depth"):
        raise Failure("unsupported_channel", stage="market")
    name = symbol(tape["symbol"])
    session = identifier(tape["session"])
    capacity = positive(tape["capacity"])
    rows = tape["rows"]
    _require(isinstance(rows, list))
    if capacity > 1024 or len(rows) > 4096:
        raise Failure("message_limit", stage="market")
    book = _Book()
    seen, generations = {}, {}
    accepted, history = [], []
    conflict = None
    for source, raw in _copies(rows):
        if conflict is not None:
            history.append(history[-1] | {"outcome": "held"})
            continue
        data, conflict = _select(channel, name, source, raw, generations, seen)
        if not isinstance(data, str) or data in ("duplicate", "conflict"):
            generations[source.path.connection] = source.path.generation
        if isinstance(data, str):
            reason = data
        else:
            seen[_key(data)] = (data, source)
            if isinstance(data, Trade):
                reason = "accepted"
                accepted.append({
                    "id": data.trade_id, "source": source.wire(), "trade_ms": data.trade_ms,
                    "price": _text(data.price), "quantity": _text(data.quantity), "buyer_maker": data.buyer_maker,
                })
            else:
                book, reason, changes = book.push(data, source, capacity)
                for change in changes:
                    span = change.change.span
                    accepted.append({
                        "range": [span.first, span.last], "source": change.source.wire(),
                        "applied_at": source.ordinal,
                    })
        step = {"outcome": reason}
        if channel == "depth":
            step.update(position=book.current.position if book.current else None, gap=book.gap,
                        snapshot_required=book.current is None, floor=book.floor)
        history.append(step)
    complete = bool(accepted) if channel == "trade" else book.current is not None and not book.pending
    usable = conflict is None and complete
    return {
        "session": session, "symbol": name, "channel": channel, "history": history, "accepted": accepted,
        "book": book.current.prices.wire() if usable and book.current else None,
        "conflict_at": conflict, "usable": usable, "every_event": False, "trade": False,
    }


def main():
    import sys
    from .transport import LIMIT, decode, encode

    try:
        body = encode(replay(decode(sys.stdin.buffer.read(LIMIT + 1))))
    except Failure as exc:
        sys.stdout.buffer.write(encode(exc.response()) + b"\n")
        return 1
    sys.stdout.buffer.write(body + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
