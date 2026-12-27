"""Closed, session-independent declarations for the recording world."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from qmtl_runtime.transport import Failure, decode, encode, fields, identifier, natural

from .composition import Program, closed_bar, expanded, on_either
from .expressions import choose, lots, partial_bid, quote, refuse, ticks, unchanged
from .graph import Field


def _size(value: int) -> int:
    if natural(value) == 0:
        raise Failure("invalid_size", stage="strategy")
    return value


def _ticks(value: int):
    if type(value) is not int or not -(2**63) <= value < 2**63:
        refuse("overflow", "ticks")


@dataclass(frozen=True, slots=True)
class Expression:
    """A bounded tree of integer operations. No callback or clock node exists."""

    op: str
    args: tuple[Expression, Expression] | int | None = None

    def __post_init__(self):
        if self.op in ("spread", "signal") and self.args is None:
            return
        if self.op == "constant":
            _ticks(self.args)
            return
        if (
            self.op in ("add", "subtract", "max", "min")
            and isinstance(self.args, tuple)
            and len(self.args) == 2
            and all(isinstance(x, Expression) for x in self.args)
        ):
            if self.depth() <= 8:
                return
        raise Failure("unsupported_operation", stage="expression")

    @classmethod
    def read(cls, node, depth=0) -> Expression:
        if depth <= 8 and isinstance(node, list):
            match node:
                case ["spread" | "signal" as tag]:
                    return cls(tag)
                case ["constant", n]:
                    return cls("constant", n)
                case ["add" | "subtract" | "min" | "max" as tag, lhs, rhs]:
                    return cls(tag, (cls.read(lhs, depth + 1), cls.read(rhs, depth + 1)))
        refuse("unsupported_operation", "filter")

    def depth(self) -> int:
        if isinstance(self.args, tuple):
            return 1 + max(x.depth() for x in self.args)
        return 0

    def wire(self) -> list:
        if isinstance(self.args, tuple):
            return [self.op, *(x.wire() for x in self.args)]
        return [self.op] if self.args is None else [self.op, self.args]


@dataclass(frozen=True, slots=True)
class Registration:
    name: str
    revision: int
    ticks: Expression

    def __post_init__(self):
        identifier(self.name)
        if (
            type(self.revision) is not int
            or self.revision != 1
            or not isinstance(self.ticks, Expression)
        ):
            refuse("no_artifact", "filter")

    @classmethod
    def read(cls, value) -> Registration:
        fields(value, {"name", "revision", "ticks"})
        return cls(value["name"], value["revision"], Expression.read(value["ticks"]))

    def wire(self) -> dict:
        return {"name": self.name, "revision": self.revision, "ticks": self.ticks.wire()}


def _price_ports(lhs: Field, rhs: Field) -> list[list[str]]:
    return [["lhs", f"quote.{lhs}", "ticks"], ["rhs", f"quote.{rhs}", "ticks"]]


def _sources(ports):
    if not isinstance(ports, list):
        refuse("invalid_port", "ports")
    table = {}
    for row in ports:
        if not isinstance(row, list) or len(row) != 3 or not all(isinstance(k, str) for k in row):
            refuse("invalid_port", "ports")
        name, source, unit = row
        if name in table:
            refuse("duplicate_port", name)
        if source.startswith("label."):
            refuse("noncausal_input", name)
        if source.endswith(".inventory") and source != "self.inventory":
            refuse("foreign_state", name)
        table[name] = (source, unit)
    return table


def _field(sources, key):
    if key not in sources:
        refuse("missing_port", key)
    source, _ = sources[key]
    if source not in ("quote.ask", "quote.bid"):
        refuse("invalid_port", key)
    return Field(source[6:])


class _Template:
    __slots__ = ()

    def export(self) -> bytes:
        return encode(self.wire())


def _ordered(d):
    return {**d, "ports": sorted(d["ports"]), "triggers": sorted(d["triggers"])}


def _legacy(raw: dict):
    if not isinstance(raw, dict):
        refuse("unsupported_schema", "ir")
    if "version" in raw:
        if "ir" in raw:
            refuse("duplicate_field", "ir")
        raw = dict(raw)
        raw["ir"] = raw.pop("version")
    if raw.get("ir") != 2:
        refuse("unsupported_schema", "ir")
    fields(raw, {"ir", "markets", "ports", "triggers", "decision"})
    m = raw["markets"]
    d = raw["decision"]
    if not isinstance(m, list) or not isinstance(d, dict):
        refuse("invalid_input", "decision")
    sources = _sources(raw["ports"])
    try:
        n = d["lots"]
        match d["op"]:
            case "target@1":
                maker = Target(m[0], d["threshold"], n)
            case "quotes@1" | "cross@1":
                lhs, rhs = _field(sources, "lhs"), _field(sources, "rhs")
                if d["op"] == "quotes@1":
                    registration = Registration.read(d["filter"]) if "filter" in d else None
                    maker = Quotes(
                        m[0],
                        d["minimum"],
                        d["maximum"],
                        d["ceiling"],
                        n,
                        d.get("ttl_ms"),
                        registration,
                        lhs,
                        rhs,
                    )
                else:
                    maker = Cross(m[0], m[1], d["minimum"], n, d["ttl_ms"], lhs, rhs)
            case _:
                refuse("unsupported_operation", "decision")
        canonical = maker.wire()
        for name, source, unit in canonical["ports"]:
            if name not in sources:
                refuse("missing_port", name)
            if source != sources[name][0]:
                refuse("invalid_port", name)
            if unit != sources[name][1]:
                refuse("type_mismatch", name)
        if encode(_ordered(canonical)) != encode(_ordered(raw)):
            refuse("invalid_input", "decision")
        return maker
    except (TypeError, IndexError, KeyError):
        refuse("invalid_input", "decision")


def read_strategy(payload: bytes) -> Strategy:
    """Read a supported v2 template or a v3 program without dropping fields."""
    if not isinstance(payload, bytes):
        raise Failure("invalid_input", stage="strategy")
    raw = decode(payload)
    if isinstance(raw, dict) and "ir" in raw and "version" in raw:
        refuse("duplicate_field", "ir")
    if isinstance(raw, dict) and raw.get("ir") == 3:
        return Program._from_wire(raw)
    return _legacy(raw)


def same_plan(declared, actual):
    if declared["ir"] == 3 and actual["ir"] == 2:
        maker = _legacy(actual)
        return (
            not (isinstance(maker, Quotes) and maker.operation is not None)
            and maker.expand().wire() == declared
        )
    return encode(_ordered(declared)) == encode(_ordered(actual))


@dataclass(frozen=True, slots=True)
class Target(_Template):
    market: str
    threshold: int
    lots: int

    def __post_init__(self):
        identifier(self.market)
        _ticks(self.threshold)
        _size(self.lots)

    def expand(self) -> Program:
        bar = closed_bar(self.market)
        return bar.target(choose(bar.close >= ticks(self.threshold), lots(self.lots), lots(0)))

    def wire(self) -> dict:
        return {
            "ir": 2,
            "markets": [self.market],
            "ports": [["close", "bar.close", "ticks"]],
            "triggers": ["bar"],
            "decision": {"op": "target@1", "threshold": self.threshold, "lots": self.lots},
        }


@dataclass(frozen=True, slots=True)
class Quotes(_Template):
    market: str
    minimum: int
    maximum: int
    ceiling: int
    lots: int
    ttl_ms: int | None = None
    operation: Registration | None = None
    lhs: Field = Field.ASK
    rhs: Field = Field.BID

    def __post_init__(self):
        identifier(self.market)
        _ticks(self.minimum)
        natural(self.maximum)
        if _size(self.lots) > _size(self.ceiling):
            raise Failure("invalid_size", stage="strategy")
        if self.ttl_ms is not None:
            _size(self.ttl_ms)
        if not isinstance(self.lhs, Field) or not isinstance(self.rhs, Field):
            refuse("invalid_port", "spread")
        if self.operation is not None and not isinstance(self.operation, Registration):
            raise Failure("no_artifact", stage="strategy")

    def expand(self) -> Program:
        return expanded(self)

    def window(self, bars: int) -> Program:
        return expanded(self, bars)

    def wire(self) -> dict:
        decision = {
            "op": "quotes@1",
            "spread": "subtractTicks@1",
            "width": "rangeTicks@1",
            "minimum": self.minimum,
            "maximum": self.maximum,
            "ceiling": self.ceiling,
            "lots": self.lots,
        }
        ports = [
            *_price_ports(self.lhs, self.rhs),
            ["bars", "closed.minute", "bars"],
            ["owned", "self.inventory", "lots"],
        ]
        triggers = ["quote"]
        if self.ttl_ms is not None:
            triggers.extend(["fill", "timer"])
            decision["ttl_ms"] = self.ttl_ms
        if self.operation is not None:
            ports.append(["signal", "observed.signal", "ticks"])
            decision["filter"] = self.operation.wire()
        return {
            "ir": 2,
            "markets": [self.market],
            "triggers": triggers,
            "ports": ports,
            "decision": decision,
        }


@dataclass(frozen=True, slots=True)
class Cross(_Template):
    left: str
    right: str
    minimum: int
    lots: int
    ttl_ms: int
    lhs: Field = Field.ASK
    rhs: Field = Field.BID

    def __post_init__(self):
        if not isinstance(self.lhs, Field) or not isinstance(self.rhs, Field):
            refuse("invalid_port", "spread")
        if identifier(self.left) == identifier(self.right):
            raise Failure("unsupported_alignment", stage="strategy")
        _ticks(self.minimum)
        _size(self.lots)
        _size(self.ttl_ms)

    def expand(self) -> Program:
        x, y = quote(self.left), quote(self.right)
        delta = x.difference(self.lhs, self.rhs) - y.difference(self.lhs, self.rhs)
        return on_either(x, y, ttl_ms=self.ttl_ms).choose(
            delta >= ticks(self.minimum), partial_bid("buy", x.bid, lots(self.lots)), unchanged()
        )

    def wire(self) -> dict:
        return {
            "ir": 2,
            "markets": [self.left, self.right],
            "ports": _price_ports(self.lhs, self.rhs),
            "triggers": ["quote"],
            "decision": {
                "op": "cross@1",
                "spread": "subtractTicks@1",
                "minimum": self.minimum,
                "lots": self.lots,
                "ttl_ms": self.ttl_ms,
            },
        }


Strategy = Target | Quotes | Cross | Program


class TrialKind(StrEnum):
    EVALUATE = "evaluate"
    SIMULATE = "simulate"


class Placement(StrEnum):
    LOCAL = "local"
    WORKER = "worker"


@dataclass(frozen=True, slots=True, init=False)
class Recording:
    """Freeze one ordered input. The execution kernel verifies market and causal cuts."""

    _payload: bytes

    @classmethod
    def read(cls, payload: bytes) -> Recording:
        return cls(decode(payload))

    def __init__(self, value: dict):
        fields(value, {"schema", "config", "history", "events"})
        if natural(value["schema"]) != 1:
            raise Failure("unsupported_state_version", stage="recording")
        fields(
            value["config"],
            {"cut", "inventory", "capacity", "first_order", "max_age", "policy_end"},
        )
        for key, maximum in (("history", 512), ("events", 1024)):
            if not isinstance(value[key], list) or not all(isinstance(x, dict) for x in value[key]):
                raise Failure("invalid_input", stage="recording")
            if len(value[key]) > maximum:
                raise Failure("buffer_limit", stage="recording")
        payload = encode(value)
        if len(payload) > 512 * 1024:
            raise Failure("buffer_limit", stage="recording")
        decode(payload)
        object.__setattr__(self, "_payload", payload)

    def wire(self) -> dict:
        return decode(self._payload)


@dataclass(frozen=True, slots=True)
class Trial:
    strategy: Strategy
    recording: Recording
    kind: TrialKind = TrialKind.SIMULATE
    placement: Placement = Placement.LOCAL
    require_latency: bool = False
    artifact: str = "current"

    def __post_init__(self):
        if not isinstance(self.strategy, Strategy) or not isinstance(self.recording, Recording):
            raise Failure("invalid_input", stage="strategy")
        if (
            not isinstance(self.kind, TrialKind)
            or not isinstance(self.placement, Placement)
            or type(self.require_latency) is not bool
        ):
            raise Failure("unsupported_capability", stage="placement")
        identifier(self.artifact)

    def wire(self) -> dict:
        return {
            "kind": self.kind.value,
            "placement": self.placement.value,
            "latency": "required" if self.require_latency else "exploratory",
            "artifact": self.artifact,
            "strategy": self.strategy.wire(),
            "recording": self.recording.wire(),
        }
