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
    if set(progress["symbols"]) != set(market.source.symbols):
        return False
    if request["op"] == "trace" and (
        progress["trace"]["plan_version"] != 1
        or set(progress["trace"]["symbols"]) != set(market.source.symbols)
        or progress["trace"]["send"] != "research_only"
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
