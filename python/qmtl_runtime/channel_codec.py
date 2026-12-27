"""Isolated book decoders. No subscription, credentials or order authority."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
from itertools import pairwise
from struct import Struct

from .market_plan import positive, symbol
from .market_stream import Quote, amount
from .transport import LIMIT, Failure, _object, decode, fields, natural


def check(condition: bool, reason: str = "invalid_input") -> None:
    if not condition:
        raise Failure(reason, stage="channel")


class Channel(str, Enum):
    JSON = "json"
    SBE = "sbe"
    TOP = "top"
    FULL = "full"

    @property
    def spot(self) -> bool:
        return self in (Channel.JSON, Channel.SBE)


def _message(raw: bytes) -> None:
    check(isinstance(raw, bytes) and bool(raw))
    check(len(raw) <= LIMIT, "message_limit")


_BBA = Struct("<HHHHqqbbqqqqB")
_HEADER = (50, 10001, 1, 0)


def _scaled(mantissa: int, exponent: int) -> Decimal:
    # Decimal arithmetic including scaleb() can round in the caller's context.
    check(mantissa > 0 and exponent != -128)
    return Decimal(f"{mantissa}e{exponent}")


def spot(raw: bytes, channel: Channel, name: str) -> tuple[Quote, int | None]:
    """Bare bookTicker or a single schema 1 v0 BestBidAskStreamEvent."""
    _message(raw)
    symbol(name)
    if channel is Channel.JSON:
        quote = Quote.parse(decode(raw))
        source = None
    else:
        check(channel is Channel.SBE, "unsupported_channel")
        check(len(raw) >= _BBA.size)
        length, template, schema, version, source, u, p, q, b, size_b, a, size_a, size = (
            _BBA.unpack_from(raw)
        )
        check((length, template, schema, version) == _HEADER, "unsupported_protocol")
        check(len(raw) == _BBA.size + size)
        check(raw.startswith(name.encode("ascii"), _BBA.size) and size == len(name), "wrong_scope")
        natural(source)
        quote = Quote(name, u, _scaled(b, p), _scaled(size_b, q), _scaled(a, p), _scaled(size_a, q))
    check(quote.name == name, "wrong_scope")
    return quote, source


@dataclass(frozen=True, slots=True)
class Market:
    id: int
    precision: int

    def __post_init__(self):
        positive(self.id)
        check(natural(self.precision) in (2, 3))

    def price(self, raw: Decimal | int) -> Decimal:
        price = _quantity(raw)
        check(price < 1)
        numerator, denominator = price.as_integer_ratio()
        check(numerator * 10**self.precision % denominator == 0, "invalid_price")
        return price


def _quantity(raw: Decimal | int) -> Decimal:
    check(type(raw) in (int, Decimal))
    value = Decimal(raw)
    check(value.is_finite() and value > 0)
    # Reject pathological decimal scales before materializing integer ratios.
    check(value.adjusted() < 32 and value.as_tuple().exponent >= -32)
    return value


@dataclass(frozen=True, slots=True)
class Level:
    price: Decimal
    size: Decimal

    def __post_init__(self):
        check(isinstance(self.price, Decimal) and isinstance(self.size, Decimal))
        check(_quantity(self.price) < 1)
        _quantity(self.size)

    @classmethod
    def parse(cls, value: list, market: Market) -> Level:
        check(isinstance(value, list) and len(value) == 2)
        return cls(market.price(value[0]), _quantity(value[1]))


@dataclass(frozen=True, slots=True)
class Settlement:
    id: str
    price: Decimal
    kind: str
    side: str
    outcome: str

    def __post_init__(self):
        check(isinstance(self.id, str) and 1 <= len(self.id) <= 80)
        check(self.id.isascii() and self.id.isdigit())
        check(isinstance(self.price, Decimal) and _quantity(self.price) < 1)
        check(self.kind in ("LIMIT", "MARKET"))
        check(self.side in ("Bid", "Ask") and self.outcome in ("Yes", "No"))

    @classmethod
    def parse(cls, value, market: Market) -> Settlement | None:
        if value is None:
            return None
        fields(value, {"marketId", "id", "price", "kind", "side", "outcome"})
        check(positive(value["marketId"]) == market.id, "wrong_scope")
        price = market.price(amount(value["price"]))
        return cls(value["id"], price, value["kind"], value["side"], value["outcome"])


@dataclass(frozen=True, slots=True)
class Projection:
    bid: Level | None
    ask: Level | None
    last: Settlement | None

    def __post_init__(self):
        for level in (self.bid, self.ask):
            check(level is None or isinstance(level, Level))
        check(self.last is None or isinstance(self.last, Settlement))

    @property
    def crossed(self) -> bool:
        return self.bid is not None and self.ask is not None and self.bid.price >= self.ask.price


@dataclass(frozen=True, slots=True)
class Sides:
    bids: tuple[Level, ...]
    asks: tuple[Level, ...]

    def __post_init__(self):
        for side, descending in ((self.bids, True), (self.asks, False)):
            check(isinstance(side, tuple) and all(isinstance(level, Level) for level in side))
            for previous, current in pairwise(side):
                if descending:
                    check(previous.price > current.price)
                else:
                    check(previous.price < current.price)

    @classmethod
    def parse(cls, raw: dict, market: Market) -> Sides:
        def levels(rows):
            check(isinstance(rows, list))
            return tuple(Level.parse(row, market) for row in rows)

        return cls(levels(raw["bids"]), levels(raw["asks"]))


@dataclass(frozen=True, slots=True)
class Full:
    source_us: int
    orders: int
    levels: Sides
    pending: Sides
    last: Settlement | None

    def __post_init__(self):
        check(natural(self.source_us) % 1000 == 0)
        natural(self.orders)
        check(isinstance(self.levels, Sides) and isinstance(self.pending, Sides))
        check(self.last is None or isinstance(self.last, Settlement))

    @property
    def projection(self) -> Projection:
        bids, asks = self.levels.bids, self.levels.asks
        return Projection(bids[0] if bids else None, asks[0] if asks else None, self.last)


def _reject(_: str):
    raise ValueError("non-finite number")


def _decimal(raw: str):
    if len(raw) > 80:
        raise ValueError("long decimal")
    return Decimal(raw)


def predict(raw: bytes, channel: Channel, market: Market) -> Projection | Full:
    _message(raw)
    check(channel is Channel.TOP or channel is Channel.FULL, "unsupported_channel")
    check(isinstance(market, Market))
    try:
        msg = json.loads(
            raw.decode("utf8"),
            parse_float=_decimal,
            parse_constant=_reject,
            object_pairs_hook=_object,
        )
    except (ValueError, InvalidOperation, RecursionError):
        raise Failure("invalid_input", stage="channel") from None
    fields(msg, {"type", "topic", "data"})
    topic = "predictTopOfBook" if channel is Channel.TOP else "predictOrderbook"
    check(msg["type"] == "M" and msg["topic"] == f"{topic}/{market.id}", "wrong_scope")
    keys = {"marketId", "lastOrderSettled"}
    if channel is Channel.TOP:
        keys.update(("bestBid", "bestAsk"))
    else:
        keys.update(
            ("version", "updateTimestampMs", "orderCount", "bids", "asks", "settlementsPending")
        )
    data = fields(msg["data"], keys)
    check(positive(data["marketId"]) == market.id, "wrong_scope")
    last = Settlement.parse(data["lastOrderSettled"], market)
    if channel is Channel.TOP:

        def optional(value):
            return None if value is None else Level.parse(value, market)

        return Projection(optional(data["bestBid"]), optional(data["bestAsk"]), last)
    check(natural(data["version"]) == 1, "unsupported_protocol")
    pending = fields(data["settlementsPending"], {"bids", "asks"})
    return Full(
        natural(data["updateTimestampMs"]) * 1000,
        data["orderCount"],
        Sides.parse(data, market),
        Sides.parse(pending, market),
        last,
    )
