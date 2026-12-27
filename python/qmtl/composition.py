"""Immutable, serializable recording programs. Private state belongs to one run."""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import chain

from qmtl_runtime.transport import decode, encode, fields, identifier

from .expressions import (
    Expr,
    Quote,
    State,
    bid,
    choose,
    full,
    inventory,
    lots,
    minutes,
    number,
    parse_expr,
    port,
    quote,
    refuse,
    require,
    ticks,
)


@dataclass(frozen=True, slots=True)
class Fill:
    market: str

    def __post_init__(self):
        identifier(self.market)


@dataclass(frozen=True, slots=True)
class Expiry:
    ttl_ms: int

    def __post_init__(self):
        if number(self.ttl_ms, "ttl_ms") <= 0:
            refuse("invalid_size", "ttl_ms")


def fill(market):
    return Fill(market)


def timer(ttl_ms):
    return Expiry(ttl_ms)


@dataclass(frozen=True, slots=True)
class Rule:
    source: Quote
    on_fill: bool = False
    expiry: Expiry | None = None
    updates: tuple[tuple[State, Expr], ...] = ()

    def __post_init__(self):
        if (
            not isinstance(self.source, Quote)
            or type(self.on_fill) is not bool
            or self.expiry is not None
            and not isinstance(self.expiry, Expiry)
        ):
            refuse("unsupported_trigger", "triggers")
        if not isinstance(self.updates, tuple) or len(self.updates) > 32:
            refuse("buffer_limit", "updates")
        keys = set()
        for item in self.updates:
            if not isinstance(item, tuple) or len(item) != 2 or not isinstance(item[0], State):
                refuse("invalid_input", "updates")
            slot, value = item
            if slot.name in keys:
                refuse("conflicting_write", slot.name)
            keys.add(slot.name)
            require(value, "bool", slot.name)

    @property
    def triggers(self):
        return ["quote"] + (["fill"] if self.on_fill else []) + (["timer"] if self.expiry else [])

    def update(self, slot, value):
        return replace(self, updates=(*self.updates, (slot, value)))

    def choose(self, guard, yes, no):
        return self.emit(choose(guard, yes, no))

    def emit(self, value):
        return Program(self, value)


def on(q, *events):
    if not isinstance(q, Quote):
        refuse("unsupported_trigger", "quote")
    extra = False
    expiry = None
    for event in events:
        if isinstance(event, Fill) and event.market != q.market:
            refuse("foreign_state", "inventory")
        if isinstance(event, Fill) and not extra:
            extra = True
        elif isinstance(event, Expiry) and expiry is None:
            expiry = event
        else:
            refuse("unsupported_trigger", "triggers")
    return Rule(q, extra, expiry)


@dataclass(frozen=True, slots=True)
class Program:
    rule: Rule
    output: Expr

    def __post_init__(self):
        if not isinstance(self.rule, Rule):
            refuse("invalid_input", "triggers")
        require(self.output, "full", "buy")
        slots = {s.name for s, _ in self.rule.updates}
        for node in self.expressions():
            if node.tag == "previous" and node.args[0] not in slots:
                refuse("foreign_state", node.args[0])
            if node.tag == "read" and not node.args[0].startswith(self.market + "."):
                if node.args[0].endswith(".inventory"):
                    refuse("foreign_state", "inventory")
                refuse("unsupported_alignment", "markets")

    @property
    def market(self):
        return self.rule.source.market

    def expressions(self):
        return chain(self.output.walk(), *(e.walk() for _, e in self.rule.updates))

    def expand(self):
        return self

    def window(self, bars):
        if not any(x.tag == "rangeTicks@1" for x in self.expressions()):
            refuse("missing_port", "range.bars")
        updates = tuple((s, e.window(bars)) for s, e in self.rule.updates)
        return Program(replace(self.rule, updates=updates), self.output.window(bars))

    def with_events(self, *events):
        return Program(
            replace(on(self.rule.source, *events), updates=self.rule.updates), self.output
        )

    def wire(self):
        ports = sorted({port(e.args[0]) for e in self.expressions() if e.tag == "read"})
        d = dict(
            op="compose@1",
            slot="buy",
            updates=sorted([s.name, s.initial, v.wire()] for s, v in self.rule.updates),
            output=self.output.wire(),
        )
        if self.rule.expiry:
            d.update(ttl_ms=self.rule.expiry.ttl_ms, expiry=["invalidate", "withdraw"])
        return dict(
            ir=3,
            markets=[self.market],
            ports=[list(p) for p in ports],
            triggers=self.rule.triggers,
            decision=d,
        )

    def export(self) -> bytes:
        return encode(self.wire())

    @classmethod
    def read(cls, payload: bytes) -> Program:
        if not isinstance(payload, bytes):
            refuse("invalid_input", "strategy")
        return cls._from_wire(decode(payload))

    @classmethod
    def _from_wire(cls, raw) -> Program:
        if not isinstance(raw, dict) or raw.get("ir") != 3:
            refuse("unsupported_schema", "ir")
        fields(raw, {"ir", "markets", "triggers", "ports", "decision"})
        markets = raw["markets"]
        if not isinstance(markets, list) or len(markets) != 1:
            refuse("unsupported_alignment", "markets")
        market = identifier(markets[0])
        d = fields(raw["decision"], {"op", "slot", "output", "updates"}, {"ttl_ms", "expiry"})
        if d["op"] != "compose@1":
            refuse("unsupported_operation", "decision")
        if d["slot"] != "buy":
            refuse("unauthorized_effect", "buy")
        triggers = raw["triggers"]
        if not isinstance(triggers, list) or not all(isinstance(x, str) for x in triggers):
            refuse("unsupported_trigger", "triggers")
        expiry = None
        if "expiry" in d or "ttl_ms" in d:
            if d.get("expiry") != ["invalidate", "withdraw"] or "ttl_ms" not in d:
                refuse("unsupported_trigger", "expiry")
            expiry = timer(d["ttl_ms"])
        rule = Rule(quote(market), "fill" in triggers, expiry)
        if sorted(triggers) != sorted(rule.triggers):
            refuse("unsupported_trigger", "triggers")
        if not isinstance(d["updates"], list) or len(d["updates"]) > 32:
            refuse("buffer_limit", "updates")
        for row in d["updates"]:
            if not isinstance(row, list) or len(row) != 3:
                refuse("invalid_input", "updates")
            k, initial, value = row
            rule = rule.update(State(k, initial), parse_expr(value, k))
        result = cls(rule, parse_expr(d["output"], "buy"))
        expected = result.wire()["ports"]
        inputs = raw["ports"]
        if not isinstance(inputs, list):
            refuse("invalid_port", "ports")
        seen = set()
        for value in inputs:
            if (
                not isinstance(value, list)
                or len(value) != 3
                or not all(isinstance(x, str) for x in value)
            ):
                refuse("invalid_port", "ports")
            name, source, unit = value
            if name in seen:
                refuse("duplicate_port", name)
            seen.add(name)
            _, src, kind = port(name)
            if source.startswith("label."):
                refuse("noncausal_input", name)
            if source.endswith(".inventory") and source != "self.inventory":
                refuse("foreign_state", "inventory")
            if source != src:
                refuse("invalid_port", name)
            if unit != kind:
                refuse("type_mismatch", name)
        if sorted(inputs) != expected:
            mismatch = seen.symmetric_difference(row[0] for row in expected)
            refuse("invalid_port", min(mismatch, default="ports"))
        return result


def expanded(maker, bars=60):
    if maker.operation is not None:
        refuse("unsupported_operation", "filter")
    q = quote(maker.market)
    width = minutes(maker.market).closed(bars).range_ticks()
    ok = (
        (q.ask - q.bid >= ticks(maker.minimum))
        & (width <= ticks(maker.maximum))
        & (inventory(maker.market) + lots(maker.lots) <= lots(maker.ceiling))
    )
    rule = Rule(
        q, maker.ttl_ms is not None, timer(maker.ttl_ms) if maker.ttl_ms is not None else None
    )
    return rule.choose(ok, full(bid("buy", q.bid, lots(maker.lots))), full())
