"""Ordered, independent snapshot replays. Outputs are observations, never orders."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from itertools import zip_longest

from .channel_codec import Channel, Full, Market, Projection, check, predict, spot
from .market_plan import positive, symbol
from .market_stream import Hold, Pick, Quote, Reason, Route, choose
from .transport import LIMIT, Failure, identifier, natural


class MarketStatus(str, Enum):
    REGISTERED = "REGISTERED"
    PRICE_PROPOSED = "PRICE_PROPOSED"
    PRICE_DISPUTED = "PRICE_DISPUTED"
    UNPAUSED = "UNPAUSED"
    PAUSED = "PAUSED"
    RESOLVED = "RESOLVED"
    REMOVED = "REMOVED"

    @property
    def open(self) -> bool:
        return self in (self.REGISTERED, self.PRICE_PROPOSED, self.PRICE_DISPUTED, self.UNPAUSED)


class Trading(str, Enum):
    OPEN = "OPEN"
    CANCEL_ONLY = "CANCEL_ONLY"
    MATCHING_NOT_ENABLED = "MATCHING_NOT_ENABLED"
    CLOSED = "CLOSED"


@dataclass(frozen=True, slots=True)
class Status:
    """A current market read and an independent trading read, scoped by the caller."""

    market: Market
    session: str
    generation: int
    state: MarketStatus
    trading: Trading
    from_us: int
    until_us: int

    def __post_init__(self):
        check(isinstance(self.market, Market) and isinstance(self.state, MarketStatus))
        identifier(self.session)
        positive(self.generation)
        check(isinstance(self.trading, Trading))
        check(natural(self.from_us) < natural(self.until_us))

    def reason(self, feed: Feed, now_us: int) -> str | None:
        if (
            feed.market != self.market
            or feed.session != self.session
            or feed.generation != self.generation
            or not self.from_us <= natural(now_us) < self.until_us
        ):
            return "status_unavailable"
        if not self.state.open:
            return self.state.value
        if self.trading is not Trading.OPEN:
            return self.trading.value
        return None


@dataclass(frozen=True, slots=True)
class Feed:
    channel: Channel
    market: str | Market
    session: str
    generation: int
    ttl_us: int

    def __post_init__(self):
        check(isinstance(self.channel, Channel))
        if self.channel.spot:
            symbol(self.market)
        else:
            check(isinstance(self.market, Market))
        identifier(self.session)
        positive(self.generation)
        positive(self.ttl_us)


@dataclass(frozen=True, slots=True)
class Arrival:
    """One validated transport boundary. The enclosing tuple provides owner order."""

    raw: bytes
    session: str
    generation: int
    received_us: int
    checked_us: int

    def __post_init__(self):
        check(isinstance(self.raw, bytes) and 0 < len(self.raw) <= LIMIT)
        identifier(self.session)
        positive(self.generation)
        check(natural(self.received_us) <= natural(self.checked_us))


@dataclass(frozen=True, slots=True)
class Interruption:
    reason: Reason
    checked_us: int

    def __post_init__(self):
        check(isinstance(self.reason, Reason))
        check(
            self.reason in (Reason.GAP, Reason.LOST, Reason.POLICY, Reason.OVERFLOW, Reason.RESTART)
        )
        natural(self.checked_us)


@dataclass(frozen=True, slots=True)
class Access:
    """Only snapshots with all required evidence may participate in a mock decision."""

    feed: Feed
    subscribed: bool
    granted: bool
    status: Status | None = None
    depth: bool = False
    every_event: bool = False

    def __post_init__(self):
        check(isinstance(self.feed, Feed))
        check(self.status is None or isinstance(self.status, Status))
        for flag in (self.subscribed, self.granted, self.depth, self.every_event):
            check(type(flag) is bool)

    def reason(self, now_us: int, observation: Observation | None) -> str | None:
        natural(now_us)
        if not self.granted:
            return "permission_changed"
        if not self.subscribed:
            return "not_subscribed"
        if self.every_event:
            return "unproven_continuity"
        if self.depth and self.feed.channel is not Channel.FULL:
            return "missing_depth"
        if observation is None or self.feed != observation.feed:
            return "missing_snapshot"
        if not observation.checked_us <= now_us < observation.expires_us:
            return "not_current"
        if isinstance(self.feed.market, Market):
            if self.status is None:
                return "status_unavailable"
            if status := self.status.reason(self.feed, now_us):
                return status
            if observation.top.crossed:
                return "crossed_snapshot"
        return None


@dataclass(frozen=True, slots=True)
class Observation:
    feed: Feed
    position: int
    received_us: int
    checked_us: int
    source_us: int | None
    book: Quote | Projection | Full

    def __post_init__(self):
        check(isinstance(self.feed, Feed))
        positive(self.position)
        check(natural(self.received_us) <= natural(self.checked_us))
        natural(self.expires_us)
        if self.source_us is not None:
            natural(self.source_us)
        if self.feed.channel.spot:
            check(isinstance(self.book, Quote) and self.feed.market == self.book.name)
            check((self.source_us is None) == (self.feed.channel is Channel.JSON))
        elif self.feed.channel is Channel.TOP:
            check(isinstance(self.book, Projection) and self.source_us is None)
        else:
            check(isinstance(self.book, Full) and self.source_us == self.book.source_us)

    @property
    def expires_us(self):
        return self.received_us + self.feed.ttl_us

    @property
    def top(self) -> Projection | Quote:
        if isinstance(self.book, Full):
            return self.book.projection
        return self.book

    @property
    def bid_size(self) -> Decimal | None:
        top = self.top
        if isinstance(top, Quote):
            return top.bid_size
        return top.bid.size if top.bid else None


@dataclass(frozen=True, slots=True)
class Skipped:
    position: int
    reason: str
    update: int | None = None


@dataclass(frozen=True, slots=True)
class Trail:
    feed: Feed
    selected: tuple[Observation, ...]
    skipped: tuple[Skipped, ...]
    held: str | None

    def recovery(self, access: Access, now_us: int) -> str | None:
        if self.feed != access.feed:
            return "different_feed"
        if self.held:
            return self.held
        return access.reason(now_us, self.selected[-1] if self.selected else None)


def _same_state(a: Full | Projection, b: Full | Projection) -> bool:
    if isinstance(a, Full) and isinstance(b, Full):
        return (a.levels, a.orders, a.pending, a.last) == (b.levels, b.orders, b.pending, b.last)
    return a == b


def replay(feed: Feed, arrivals: tuple[Arrival | Interruption, ...]) -> Trail:
    """An isolated owner. Conflict, session change and gap require a new baseline.

    No continuity is inferred from book update IDs, server times or equal prices.
    """
    check(isinstance(feed, Feed) and isinstance(arrivals, tuple))
    seen = {}
    accepted = []
    skipped = []
    active = Route(1, feed.generation)
    held = None
    checked = 0
    latest_source_us = 0
    for k, frame in enumerate(arrivals, 1):
        check(
            isinstance(frame, (Arrival, Interruption)) and frame.checked_us >= checked,
            "noncausal_input",
        )
        checked = frame.checked_us
        if isinstance(frame, Interruption) and not held:
            held = frame.reason.value
        if held:
            skipped.append(Skipped(k, held))
            continue
        prior = accepted[-1] if accepted else None
        if frame.generation != feed.generation:
            skipped.append(Skipped(k, Reason.RETIRED.value))
            continue
        if frame.session != feed.session:
            held = Reason.SESSION.value
            skipped.append(Skipped(k, held))
            continue
        if feed.channel.spot:
            book, source = spot(frame.raw, feed.channel, feed.market)
            candidate = Pick(book, active, feed.session, k, frame.received_us, checked, source)
            decision = choose(
                candidate,
                active=active,
                session=feed.session,
                position=prior.book.update if prior else None,
                previous=seen.get(book.update),
            )
            if isinstance(decision, Hold):
                held = decision.reason.value
                skipped.append(Skipped(k, held, book.update))
                continue
            if isinstance(decision, Reason):
                skipped.append(Skipped(k, decision.value, book.update))
                continue
            seen[book.update] = book
        else:
            book = predict(frame.raw, feed.channel, feed.market)
            source = book.source_us if isinstance(book, Full) else None
            if source is not None:
                if source < latest_source_us:
                    skipped.append(Skipped(k, Reason.OLD.value))
                    continue
                # A repeated state can rule out an older snapshot without renewing the book.
                latest_source_us = source
            if prior and _same_state(book, prior.book):
                skipped.append(Skipped(k, Reason.DUPLICATE.value))
                continue
        observation = Observation(feed, k, frame.received_us, checked, source, book)
        if checked >= observation.expires_us:
            held = "expired_before_use"
            skipped.append(Skipped(k, held))
            continue
        accepted.append(observation)
    return Trail(feed, tuple(accepted), tuple(skipped), held)


class Pulse(str, Enum):
    NEW = "new"
    CANCEL = "cancel"


@dataclass(frozen=True, slots=True)
class Decision:
    observation: Observation
    signal: bool
    command: Pulse | None


def decisions(trail: Trail, access: Access, minimum_bid: Decimal) -> tuple[Decision, ...]:
    """Threshold transitions on accepted snapshots only. Never publish to an SDK."""
    check(isinstance(minimum_bid, Decimal) and minimum_bid.is_finite() and minimum_bid > 0)
    check(trail.feed == access.feed, "wrong_scope")
    previous = False
    result = []
    for cut in trail.selected:
        if reason := access.reason(cut.checked_us, cut):
            raise Failure(reason, stage="channel")
        size = cut.bid_size
        signal = size is not None and size >= minimum_bid
        action = None
        if signal != previous:
            action = Pulse.NEW if signal else Pulse.CANCEL
        result.append(Decision(cut, signal, action))
        previous = signal
    return tuple(result)


def first_different(a: tuple[Decision, ...], b: tuple[Decision, ...]) -> dict[str, int | None]:
    """Compare projections at accepted positions. An absent position is observable."""

    def command_key(decision):
        if decision.command is None:
            return None
        book = decision.observation.book
        if isinstance(book, Quote):
            return (book.update, decision.command)
        return decision.command

    result = dict(observation=None, signal=None, command=None)
    for i, (left, right) in enumerate(zip_longest(a, b), 1):
        if left is None or right is None:
            return {key: cut or i for key, cut in result.items()}
        if result["observation"] is None and left.observation.top != right.observation.top:
            result["observation"] = i
        if result["signal"] is None and left.signal != right.signal:
            result["signal"] = i
        if result["command"] is None and command_key(left) != command_key(right):
            result["command"] = i
        if all(result.values()):
            break
    return result
