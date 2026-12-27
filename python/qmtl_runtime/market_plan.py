"""One logical research source, independent of its physical reception plan."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256

from .transport import Failure, encode, fields, identifier, natural

MAX_STREAMS = 64
MAX_CONNECTIONS = 32
SYMBOL = re.compile(r"[A-Z0-9]{1,32}")


def positive(value: int) -> int:
    if not natural(value):
        raise Failure("invalid_input", stage="market")
    return value


def symbol(value: str) -> str:
    if not isinstance(value, str) or not SYMBOL.fullmatch(value):
        raise Failure("invalid_input", stage="market")
    return value


@dataclass(frozen=True, slots=True)
class BookTicker:
    symbols: tuple[str, ...]
    connections: int = 1
    shards: int | None = None

    def __post_init__(self):
        positive(self.connections)
        if not isinstance(self.symbols, tuple) or not self.symbols:
            raise Failure("invalid_input", stage="market")
        normalized = tuple(sorted({symbol(name) for name in self.symbols}))
        object.__setattr__(self, "symbols", normalized)
        if self.shards is not None and positive(self.shards) > len(normalized):
            raise Failure("invalid_input", stage="market")
        if self.group_count < self.minimum_groups or self.requested > MAX_CONNECTIONS:
            raise Failure("capacity_exceeded", stage="market")

    @property
    def minimum_groups(self) -> int:
        return (len(self.symbols) + MAX_STREAMS - 1) // MAX_STREAMS

    @property
    def group_count(self) -> int:
        return self.shards if self.shards is not None else self.minimum_groups

    @property
    def requested(self) -> int:
        return self.group_count * self.connections

    @property
    def groups(self) -> tuple[tuple[str, ...], ...]:
        return tuple(self.symbols[i :: self.group_count] for i in range(self.group_count))

    def latest(self, ttl_us: int, minimum_bps: int) -> Market:
        return Market(self, ttl_us, minimum_bps)


class Binance:
    @staticmethod
    def book_ticker(
        symbols: str | Iterable[str], *, connections: int = 1, shards: int | None = None
    ) -> BookTicker:
        try:
            names = (symbols,) if isinstance(symbols, str) else tuple(symbols)
        except TypeError:
            raise Failure("invalid_input", stage="market") from None
        return BookTicker(names, connections, shards)


@dataclass(frozen=True, slots=True)
class Market:
    source: BookTicker
    ttl_us: int
    minimum_bps: int

    def __post_init__(self):
        if not isinstance(self.source, BookTicker):
            raise Failure("invalid_input", stage="market")
        positive(self.ttl_us)
        natural(self.minimum_bps)

    @property
    def logical(self) -> dict:
        return dict(
            source=dict(
                venue="binance-spot", channel="bookTicker", symbols=list(self.source.symbols)
            ),
            observation=dict(policy="latest_snapshot", ttl_us=self.ttl_us),
            decision=dict(op="spreadBps@1", minimum_bps=self.minimum_bps),
        )

    @property
    def graph(self) -> str:
        return sha256(encode(self.logical)).hexdigest()

    def wire(self) -> dict:
        return dict(
            ir=1,
            kind="receive",
            logical=self.logical,
            reception=dict(connections=self.source.connections, shards=self.source.shards),
        )

    def plan(self) -> dict:
        return dict(
            **self.wire(),
            version=1,
            groups=[list(group) for group in self.source.groups],
            requested=self.source.requested,
        )

    @classmethod
    def parse(cls, raw: dict) -> Market:
        fields(raw, {"ir", "kind", "logical", "reception"})
        if raw["kind"] != "receive" or natural(raw["ir"]) != 1:
            raise Failure("unsupported_ir", stage="market")
        logical = fields(raw["logical"], {"source", "observation", "decision"})
        source = fields(logical["source"], {"venue", "channel", "symbols"})
        if source["venue"] != "binance-spot" or source["channel"] != "bookTicker":
            raise Failure("unsupported_channel", stage="market")
        obs = fields(logical["observation"], {"policy", "ttl_us"})
        if obs["policy"] != "latest_snapshot":
            raise Failure("unsupported_observation", stage="market")
        decision = fields(logical["decision"], {"op", "minimum_bps"})
        if decision["op"] != "spreadBps@1":
            raise Failure("unsupported_operation", stage="market")
        plan = fields(raw["reception"], {"connections", "shards"})
        if not isinstance(source["symbols"], list):
            raise Failure("invalid_input", stage="market")
        return cls(
            BookTicker(tuple(source["symbols"]), plan["connections"], plan["shards"]),
            obs["ttl_us"],
            decision["minimum_bps"],
        )

    @classmethod
    def from_plan(cls, plan: dict) -> Market:
        fields(plan, {"ir", "kind", "logical", "reception", "version", "groups", "requested"})
        wire = {k: plan[k] for k in ("ir", "kind", "logical", "reception")}
        market = cls.parse(wire)
        if encode(market.plan()) != encode(plan):
            raise Failure("invalid_input", stage="market")
        return market


MAX_PAGE = 256


def _digest(value: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise Failure("invalid_checkpoint", stage="market")
    return value


@dataclass(frozen=True, slots=True)
class Cursor:
    run: str
    name: str
    after: int
    previous: str
    through: int
    digest: str

    def __post_init__(self):
        identifier(self.run)
        symbol(self.name)
        if not positive(self.after) < positive(self.through):
            raise Failure("invalid_checkpoint", stage="market")
        _digest(self.previous)
        _digest(self.digest)

    @classmethod
    def parse(cls, raw: dict) -> Cursor:
        fields(raw, {"run", "symbol", "after", "previous", "through", "digest"})
        return cls(
            raw["run"], raw["symbol"], raw["after"], raw["previous"], raw["through"], raw["digest"]
        )

    def wire(self) -> dict:
        return dict(
            run=self.run,
            symbol=self.name,
            after=self.after,
            previous=self.previous,
            through=self.through,
            digest=self.digest,
        )


@dataclass(frozen=True, slots=True)
class HistoryQuery:
    name: str
    limit: int
    cursor: Cursor | None

    def __post_init__(self):
        symbol(self.name)
        if positive(self.limit) > MAX_PAGE:
            raise Failure("invalid_input", stage="market")
        if self.cursor is not None and (
            not isinstance(self.cursor, Cursor) or self.cursor.name != self.name
        ):
            raise Failure("invalid_checkpoint", stage="market")

    @classmethod
    def parse(cls, raw: dict) -> HistoryQuery:
        fields(raw, {"symbol", "limit", "cursor"})
        cursor = raw["cursor"]
        return cls(raw["symbol"], raw["limit"], None if cursor is None else Cursor.parse(cursor))

    def wire(self) -> dict:
        return dict(
            symbol=self.name, limit=self.limit, cursor=self.cursor.wire() if self.cursor else None
        )

    @property
    def after(self) -> int:
        return self.cursor.after if self.cursor else 0

    def check(self, run: str, source: BookTicker) -> None:
        if self.name not in source.symbols:
            raise Failure("wrong_scope", stage="market")
        if self.cursor and self.cursor.run != run:
            raise Failure("invalid_checkpoint", stage="market")

    def matches(self, run: str, page: dict) -> bool:
        through = natural(page["through"])
        digest = _digest(page["digest"])
        if (
            page["symbol"] != self.name
            or natural(page["after"]) != self.after
            or self.cursor
            and (self.cursor.through != through or self.cursor.digest != digest)
        ):
            return False
        end = min(through, self.after + self.limit)
        rows = page["rows"]
        if not isinstance(rows, list) or len(rows) != end - self.after:
            return False
        for ordinal, row in enumerate(rows, self.after + 1):
            if (
                positive(row["ordinal"]) != ordinal
                or row["kind"] not in ("pick", "apply", "hold")
                or not isinstance(row["value"], dict)
            ):
                return False
            _digest(row["digest"])
            if row["kind"] == "pick" and row["value"]["quote"]["s"] != self.name:
                return False
        if end == through:
            return page["next"] is None and (not rows or rows[-1]["digest"] == digest)
        return Cursor.parse(page["next"]) == Cursor(
            run, self.name, end, rows[-1]["digest"], through, digest
        )


def matches(receipt: dict, progress: dict, request: dict) -> bool:
    """Bind even partial connection status to the request that was accepted."""
    market = Market.from_plan(receipt["plan"])
    if request["op"] == "submit" and Market.parse(request["dag"]) != market:
        return False
    if request["op"] == "unsubscribe" and progress["complete"] is not True:
        return False
    groups = progress["groups"]
    if not isinstance(groups, list) or len(groups) != market.source.group_count:
        return False
    if not isinstance(progress["symbols"], dict) or set(progress["symbols"]) != set(
        market.source.symbols
    ):
        return False
    if request["op"] == "trace":
        trace = progress["trace"]
        if positive(trace["plan_version"]) != 1 or trace["send"] != "research_only":
            return False
        if "page" in request:
            query = HistoryQuery.parse(request["page"])
            query.check(receipt["run"], market.source)
            if not query.matches(receipt["run"], trace["page"]):
                return False
        elif (
            not isinstance(trace["symbols"], dict)
            or trace["symbols"].keys() != progress["symbols"].keys()
        ):
            return False
    active = 0
    for status, group in zip(groups, market.source.groups, strict=True):
        if status["symbols"] != list(group):
            return False
        count = natural(status["active"], upper=market.source.connections)
        if "paths" in status:
            paths = status["paths"]
            if len(paths) != market.source.connections:
                return False
            for i, path in enumerate(paths, 1):
                if positive(path["connection"]) != i:
                    return False
                if path["reason"] is None:
                    positive(path["generation"])
                else:
                    identifier(path["reason"])
            if sum(path["reason"] is None for path in paths) != count:
                return False
        elif count or not identifier(status["shortfall"]):
            return False
        active += count
    return (
        progress["trading"] is False
        and progress["new_exposure_allowed"] is False
        and progress["graph"] == receipt["graph"] == market.graph
        and progress["run"] == receipt["run"]
        and natural(progress["requested"]) == market.source.requested
        and natural(progress["active"]) == active
        and progress["complete"] is (progress["state"] == "complete")
        and (not progress["complete"] or not active)
    )
