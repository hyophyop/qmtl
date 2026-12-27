"""Pure stream transitions. The owner orders checks, never their timestamps."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import Enum

from .market_plan import positive, symbol
from .transport import Failure, fields, identifier, natural

SESSION = "binance-spot"
NUMBER = re.compile(r"[0-9]{1,32}(?:\.[0-9]{1,32})?")


def _invalid() -> Failure:
    return Failure("invalid_input", stage="market")


def amount(raw: str) -> Decimal:
    if not isinstance(raw, str) or not NUMBER.fullmatch(raw):
        raise _invalid()
    value = Decimal(raw)
    if not value:
        raise _invalid()
    return value


def _text(value: Decimal) -> str:
    integer, _, fraction = format(value, "f").partition(".")
    fraction = fraction.rstrip("0")
    return integer + ("." + fraction if fraction else "")


@dataclass(frozen=True, slots=True)
class Quote:
    name: str
    update: int
    bid: Decimal
    bid_size: Decimal
    ask: Decimal
    ask_size: Decimal

    def __post_init__(self):
        symbol(self.name)
        natural(self.update)
        for price in (self.bid, self.bid_size, self.ask, self.ask_size):
            if not isinstance(price, Decimal) or not price.is_finite() or price <= 0:
                raise _invalid()
        if self.ask <= self.bid:
            raise _invalid()

    @classmethod
    def parse(cls, data: dict) -> Quote:
        fields(data, {"s", "u", "b", "B", "a", "A"})
        return cls(data["s"], data["u"], *(amount(data[k]) for k in ("b", "B", "a", "A")))

    def wire(self) -> dict:
        return dict(
            s=self.name,
            u=self.update,
            b=_text(self.bid),
            B=_text(self.bid_size),
            a=_text(self.ask),
            A=_text(self.ask_size),
        )

    def wide(self, minimum_bps: int) -> bool:
        # Integer products also cover tiny prices, beyond the ambient Decimal precision.
        bid, den_b = self.bid.as_integer_ratio()
        ask, den_a = self.ask.as_integer_ratio()
        return 10000 * ask * den_b >= (10000 + minimum_bps) * bid * den_a


@dataclass(frozen=True, slots=True)
class Route:
    connection: int
    generation: int

    def __post_init__(self):
        positive(self.connection)
        positive(self.generation)


@dataclass(frozen=True, slots=True)
class Pick:
    """The observation retained for replay, including its original TTL anchor."""

    quote: Quote
    path: Route
    session: str
    owner_order: int
    received_us: int
    checked_us: int
    source_us: int | None = None

    def __post_init__(self):
        if not isinstance(self.quote, Quote) or not isinstance(self.path, Route):
            raise _invalid()
        identifier(self.session)
        positive(self.owner_order)
        if self.source_us is not None:
            natural(self.source_us)
        if natural(self.received_us) > natural(self.checked_us):
            raise _invalid()

    def wire(self) -> dict:
        return dict(
            quote=self.quote.wire(),
            connection=self.path.connection,
            generation=self.path.generation,
            session=self.session,
            owner_order=self.owner_order,
            received_us=self.received_us,
            selected_us=self.checked_us,
            source_us=self.source_us,
        )

    @classmethod
    def parse(cls, raw: dict) -> Pick:
        fields(
            raw,
            {
                "quote",
                "connection",
                "generation",
                "session",
                "owner_order",
                "received_us",
                "selected_us",
                "source_us",
            },
        )
        return cls(
            Quote.parse(raw["quote"]),
            Route(raw["connection"], raw["generation"]),
            raw["session"],
            raw["owner_order"],
            raw["received_us"],
            raw["selected_us"],
            raw["source_us"],
        )

    def decision(self, *, at_us: int, ttl_us: int, minimum_bps: int) -> str:
        if at_us >= self.received_us + ttl_us:
            return "expired"
        return "wide" if self.quote.wide(minimum_bps) else "narrow"


class Reason(str, Enum):
    OLD = "stale"
    RETIRED = "retired"
    DUPLICATE = "duplicate"
    CONFLICT = "source_conflict_market"
    SESSION = "source_session_changed"
    GAP = "missing"
    OVERFLOW = "queue_overflow"
    LOST = "disconnected"
    RESTART = "restart"
    POLICY = "permission_changed"


@dataclass(frozen=True, slots=True)
class Hold:
    reason: Reason
    start: int
    until: int | None = None

    def __post_init__(self):
        if not isinstance(self.reason, Reason):
            raise _invalid()
        natural(self.start)
        if self.until is not None and natural(self.until) < self.start:
            raise _invalid()

    @property
    def sealed(self) -> bool:
        return self.reason in (Reason.CONFLICT, Reason.SESSION)

    def wire(self) -> dict:
        return {"reason": self.reason.value, "from": self.start, "through": self.until}


def choose(
    copy: Pick, *, active: Route | None, session: str, position: int | None, previous: Quote | None
) -> Pick | Reason | Hold:
    """Check a copy against this source's prior identity, even behind the head."""
    if copy.path != active:
        return Reason.RETIRED
    u = copy.quote.update
    if copy.session != session:
        return Hold(Reason.SESSION, u)
    if previous is not None:
        if previous.update != u or previous.name != copy.quote.name:
            raise _invalid()
        return Reason.DUPLICATE if previous == copy.quote else Hold(Reason.CONFLICT, u, u)
    if position is not None and u <= position:
        return Reason.OLD
    return copy


@dataclass(frozen=True, slots=True)
class Contiguous:
    """For feeds with an independently proved successor, never for bookTicker IDs."""

    position: int
    waiting: tuple[Pick, ...] = ()
    blocked: Hold | None = None

    def __post_init__(self):
        natural(self.position)
        updates = [p.quote.update for p in self.waiting]
        if updates != sorted(set(updates)) or any(u <= self.position + 1 for u in updates):
            raise _invalid()

    @property
    def hold(self) -> Hold | None:
        if self.blocked or not self.waiting:
            return self.blocked
        return Hold(Reason.GAP, self.position + 1, self.waiting[0].quote.update - 1)

    def offer(self, pick: Pick, *, capacity: int) -> tuple[Contiguous, tuple[Pick, ...]]:
        """Call after choose, with pending copies included in the identity lookup."""
        if self.blocked:
            return self, ()
        next_id = self.position + 1
        if pick.quote.update < next_id:
            raise _invalid()
        if pick.quote.update > next_id:
            if len(self.waiting) >= capacity:
                return replace(self, blocked=Hold(Reason.OVERFLOW, next_id)), ()
            return replace(
                self, waiting=tuple(sorted((*self.waiting, pick), key=lambda p: p.quote.update))
            ), ()
        ready = [pick]
        for row in self.waiting:
            if row.quote.update != ready[-1].quote.update + 1:
                break
            ready.append(row)
        return Contiguous(ready[-1].quote.update, self.waiting[len(ready) - 1 :]), tuple(ready)


@dataclass(frozen=True, slots=True)
class Trade:
    """Public print identity. A trade ID is not a proof of complete history."""

    name: str
    trade_id: int
    trade_ms: int
    price: Decimal
    quantity: Decimal
    buyer_maker: bool

    def __post_init__(self):
        symbol(self.name)
        natural(self.trade_id)
        natural(self.trade_ms)
        if type(self.buyer_maker) is not bool:
            raise _invalid()
        for number in (self.price, self.quantity):
            if not isinstance(number, Decimal) or not number.is_finite() or number <= 0:
                raise _invalid()

    @classmethod
    def parse(cls, data: dict) -> Trade:
        fields(data, {"s", "t", "T", "p", "q", "m"}, {"e", "E", "M"})
        if data.get("e", "trade") != "trade":
            raise _invalid()
        if "E" in data:
            natural(data["E"])
        return cls(data["s"], data["t"], data["T"], amount(data["p"]), amount(data["q"]), data["m"])

    def compare(self, prior: Trade | None) -> Trade | Reason | Hold:
        if prior is None:
            return self
        if (prior.name, prior.trade_id) != (self.name, self.trade_id):
            raise _invalid()
        return (
            Reason.DUPLICATE
            if self == prior
            else Hold(Reason.CONFLICT, self.trade_id, self.trade_id)
        )


@dataclass(frozen=True, slots=True)
class DepthRange:
    first: int
    last: int

    def __post_init__(self):
        if natural(self.first) > natural(self.last):
            raise _invalid()


@dataclass(frozen=True, slots=True)
class Depth:
    """Continuity of incremental ranges only. A snapshot cannot restore old decisions."""

    position: int
    pending: tuple[DepthRange, ...] = ()

    def __post_init__(self):
        natural(self.position)
        if any(row.first <= self.position + 1 for row in self.pending):
            raise _invalid()

    @property
    def missing(self) -> Hold | None:
        if not self.pending:
            return None
        return Hold(Reason.GAP, self.position + 1, min(row.first for row in self.pending) - 1)

    def offer(self, update: DepthRange) -> Depth:
        return Depth._join(self.position, (*self.pending, update))

    def resync(self, snapshot: int) -> Depth:
        if natural(snapshot) < self.position:
            raise _invalid()
        return self._join(snapshot, self.pending)

    @classmethod
    def _join(cls, position: int, rows: tuple[DepthRange, ...]) -> Depth:
        remaining = []
        for r in sorted(set(rows), key=lambda x: (x.first, x.last)):
            if r.first <= position + 1:
                position = max(position, r.last)
            else:
                remaining.append(r)
        return cls(position, tuple(remaining))
