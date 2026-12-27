"""Pure expression builders. Only the kernel can authorize and execute a program."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import NoReturn

from qmtl_runtime.operation_rules import Port, Spec
from qmtl_runtime.transport import Failure, identifier

from .graph import Field

PORTS = {
    "ask": ("quote.ask", "ticks"),
    "bid": ("quote.bid", "ticks"),
    "close": ("bar.close", "ticks"),
    "inventory": ("self.inventory", "lots"),
    "minute": ("closed.minute", "bars"),
}


def refuse(code: str, port: str) -> NoReturn:
    raise Failure(code, stage="strategy", context={"port": port})


def number(n, site):
    if type(n) is not int or not -(2**63) <= n < 2**63:
        refuse("overflow", site)
    return n


def count(n):
    if type(n) is not int or not 1 <= n <= 512:
        refuse("invalid_size", "count")
    return n


def age_limit(ms):
    if type(ms) is not int or not 0 <= ms < 2**63:
        refuse("invalid_size", "max_age_ms")


def port(name):
    if not isinstance(name, str):
        refuse("invalid_port", "read")
    m, _, k = name.partition(".")
    if k not in PORTS:
        refuse("invalid_port", name)
    identifier(m)
    return (name, *PORTS[k])


def sources(ports):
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


def require(value, unit, at):
    if not isinstance(value, Expr) or value.unit != unit:
        refuse("type_mismatch", at)
    return value


def check_quantity(value, minimum, site):
    """Reject invalid literal alternatives even on paths not yet selected."""
    if value.tag == "lots" and value.args[0] < minimum:
        refuse("invalid_size", site)
    if value.tag == "choose":
        for child in value.args[1:]:
            check_quantity(child, minimum, site)


def unit(tag, args):
    match (tag, *args):
        case ("op", Spec() as op, arg):
            op.require(Port.EDGE)
            require(arg, "ticks", "edge")
            return "ticks"
        case ("read", name):
            return port(name)[2]
        case ("ticks" | "lots", n):
            number(n, tag)
            return tag
        case ("bool", bool()) | ("is_fill",):
            return "bool"
        case ("previous", k, *kind):
            identifier(k)
            if not kind:
                return "bool"
            if len(kind) != 1 or kind[0] not in ("ticks", "lots"):
                refuse("type_mismatch", k)
            return kind[0]
        case ("rangeTicks@2", _, _):
            refuse("missing_port", "max_age_ms")
        case ("rangeTicks@2", x, n, ms):
            require(x, "bars", "range.bars")
            count(n)
            age_limit(ms)
            return "ticks"
        case ("rangeTicks@1", x, n):
            require(x, "bars", "range.bars")
            count(n)
            return "ticks"
        case ("subtractTicks@1", a, b):
            require(a, "ticks", "subtract.lhs")
            require(b, "ticks", "subtract.rhs")
            return "ticks"
        case ("ge@1" | "le@1" | "add@1", a, b):
            op = "add" if tag == "add@1" else "compare"
            if not isinstance(a, Expr) or a.unit not in ("ticks", "lots"):
                refuse("type_mismatch", op + ".lhs")
            require(b, a.unit, op + ".rhs")
            return a.unit if tag == "add@1" else "bool"
        case ("and@1", a, b):
            require(a, "bool", "and.lhs")
            require(b, "bool", "and.rhs")
            return "bool"
        case ("choose", guard, yes, no):
            require(guard, "bool", "choose.if")
            if not isinstance(yes, Expr) or yes.unit == "bars":
                refuse("type_mismatch", "choose.yes")
            require(no, yes.unit, "choose.no")
            return yes.unit
        case ("bid" | "partial_bid", str(k), p, n):
            if k != "buy":
                refuse("unauthorized_effect", k)
            require(p, "ticks", "buy.price")
            require(n, "lots", "buy.lots")
            check_quantity(n, 1, "buy.lots")
            return "full" if tag == "bid" else "partial"
        case ("unchanged",):
            return "partial"
        case ("empty",):
            return "full"
        case ("next", str(k)):
            refuse("cycle", k)
        case ("command", str(k)):
            refuse("unauthorized_effect", k)
        case _:
            refuse("unsupported_operation", str(tag))


@dataclass(frozen=True, slots=True, init=False)
class Expr:
    tag: str
    args: tuple
    unit: str = field(init=False)
    depth: int = field(init=False, repr=False)
    nodes: int = field(init=False, repr=False)

    def __init__(self, tag, *args):
        if not isinstance(tag, str):
            refuse("invalid_input", "expression")
        kind = unit(tag, args)
        depth, nodes = 0, 1
        for child in args:
            if isinstance(child, Expr):
                depth = max(depth, child.depth + 1)
                nodes += child.nodes
        if depth > 32 or nodes > 8192:
            refuse("buffer_limit", "expression")
        object.__setattr__(self, "tag", tag)
        object.__setattr__(self, "args", args)
        object.__setattr__(self, "unit", kind)
        object.__setattr__(self, "depth", depth)
        object.__setattr__(self, "nodes", nodes)

    def __bool__(self):
        raise Failure(
            "symbolic_condition",
            stage="strategy",
            context={"expression": self.tag, "use": "& or choose(condition, yes, no)"},
        )

    def __and__(self, other):
        return Expr("and@1", self, other)

    def __sub__(self, other):
        return Expr("subtractTicks@1", self, other)

    def __add__(self, other):
        return Expr("add@1", self, other)

    def __ge__(self, other):
        return Expr("ge@1", self, other)

    def __le__(self, other):
        return Expr("le@1", self, other)

    def walk(self):
        pending = [self]
        while pending:
            node = pending.pop()
            yield node
            if node.depth == 0:
                continue
            for child in reversed(node.args):
                if isinstance(child, Expr):
                    pending.append(child)

    def wire(self):
        # A registered operation has an expression input. Leaves only carry scalars.
        if self.depth == 0:
            return [self.tag, *self.args]
        data = [self.tag]
        for arg in self.args:
            data.append(arg.wire() if isinstance(arg, (Expr, Spec)) else arg)
        return data

    def window(self, bars):
        if self.tag in ("rangeTicks@1", "rangeTicks@2"):
            return Expr(self.tag, self.args[0], bars, *self.args[2:])
        return Expr(self.tag, *(a.window(bars) if isinstance(a, Expr) else a for a in self.args))


# These leaves contain no user data. The expression is immutable and wire() makes a fresh list.
_EMPTY = Expr("empty")
_UNCHANGED = Expr("unchanged")
_FILL = Expr("is_fill")
_FALSE, _TRUE = Expr("bool", False), Expr("bool", True)
_LEAVES = {e.tag: e for e in (_EMPTY, _UNCHANGED, _FILL)}


def parse_expr(value, at, depth=0):
    if depth > 32:
        refuse("buffer_limit", at)
    if not isinstance(value, list) or not value or not isinstance(value[0], str):
        refuse("invalid_input", at)
    tag, *args = value
    if not args and tag in _LEAVES:
        return _LEAVES[tag]
    if tag in ("rangeTicks@1", "rangeTicks@2") and args:
        return Expr(tag, parse_expr(args[0], "range.bars", depth + 1), *args[1:])
    if tag == "op":
        if len(args) != 2:
            refuse("invalid_port", "edge")
        return Expr("op", Spec.read(args[0]), parse_expr(args[1], "edge", depth + 1))
    if tag == "read" and len(args) == 1 and isinstance(args[0], str):
        if args[0].startswith("label."):
            refuse("noncausal_input", at)
    if len(args) == 1 and not isinstance(args[0], list):
        return boolean(args[0]) if tag == "bool" else Expr(tag, args[0])
    op = {
        "ge@1": "compare",
        "le@1": "compare",
        "add@1": "add",
        "subtractTicks@1": "subtract",
        "and@1": "and",
    }.get(tag)
    if tag == "choose":
        sites = ("choose.if", "choose.yes", "choose.no")
    elif tag in ("bid", "partial_bid"):
        sites = ("buy", "buy.price", "buy.lots")
    else:
        sites = (op + ".lhs", op + ".rhs") if op else ()
    return Expr(
        tag,
        *(
            parse_expr(x, sites[i] if i < len(sites) else at, depth + 1)
            if isinstance(x, list)
            else x
            for i, x in enumerate(args)
        ),
    )


@dataclass(frozen=True, slots=True)
class Quote:
    market: str

    def __post_init__(self):
        identifier(self.market)

    def difference(self, lhs: Field, rhs: Field):
        if not isinstance(lhs, Field) or not isinstance(rhs, Field):
            refuse("invalid_port", "spread")
        return Expr("read", f"{self.market}.{lhs}") - Expr("read", f"{self.market}.{rhs}")

    @property
    def ask(self):
        return Expr("read", f"{self.market}.ask")

    @property
    def bid(self):
        return Expr("read", f"{self.market}.bid")


@dataclass(frozen=True, slots=True)
class ClosedMinutes:
    market: str
    bars: int

    def __post_init__(self):
        identifier(self.market)
        count(self.bars)

    def allow_previous(self, *, max_age_ms: int):
        """Accept the latest confirmed close only while its age is in bounds."""
        return BoundedMinutes(self, max_age_ms)

    def range_ticks(self):
        return Expr("rangeTicks@1", Expr("read", f"{self.market}.minute"), self.bars)


@dataclass(frozen=True, slots=True)
class BoundedMinutes:
    closed: ClosedMinutes
    max_age_ms: int

    def __post_init__(self):
        if not isinstance(self.closed, ClosedMinutes):
            refuse("type_mismatch", "range.bars")
        age_limit(self.max_age_ms)

    def range_ticks(self):
        return Expr(
            "rangeTicks@2",
            Expr("read", f"{self.closed.market}.minute"),
            self.closed.bars,
            self.max_age_ms,
        )


@dataclass(frozen=True, slots=True)
class Minutes:
    market: str

    def __post_init__(self):
        identifier(self.market)

    def closed(self, bars):
        return ClosedMinutes(self.market, bars)


@dataclass(frozen=True, slots=True)
class State:
    name: str
    initial: bool | Expr

    def __post_init__(self):
        identifier(self.name)
        if type(self.initial) is not bool and not (
            isinstance(self.initial, Expr) and self.initial.tag in ("ticks", "lots")
        ):
            refuse("type_mismatch", self.name)

    @classmethod
    def read(cls, name, initial):
        identifier(name)
        if type(initial) is bool:
            return cls(name, initial)
        match initial:
            case ["ticks" | "lots" as unit, n] if type(n) is int:
                return cls(name, Expr(unit, number(n, name)))
        refuse("type_mismatch", name)

    @property
    def unit(self):
        return "bool" if type(self.initial) is bool else self.initial.unit

    @property
    def value(self):
        if self.unit == "bool":
            return Expr("previous", self.name)
        return Expr("previous", self.name, self.unit)

    def assignment(self, expression: Expr):
        seed = self.initial.wire() if isinstance(self.initial, Expr) else self.initial
        return [self.name, seed, expression.wire()]


def quote(market):
    return Quote(market)


def minutes(market):
    return Minutes(market)


def state(name, initial):
    return State(name, initial)


def inventory(market):
    return Expr("read", f"{identifier(market)}.inventory")


def lots(n):
    return Expr("lots", n)


def ticks(n):
    return Expr("ticks", n)


def is_fill() -> Expr:
    """True only on a new posting to this strategy's own inventory."""
    return _FILL


def boolean(b):
    if type(b) is not bool:
        refuse("unsupported_operation", "bool")
    return _TRUE if b else _FALSE


def choose(condition, yes, no):
    return Expr("choose", condition, yes, no)


def bid(slot, price, size):
    return Expr("bid", slot, price, size)


def partial_bid(slot, price, size):
    return Expr("partial_bid", slot, price, size)


def unchanged():
    return _UNCHANGED


def full(*orders):
    if not orders:
        return _EMPTY
    if len(orders) > 1:
        refuse("conflicting_write", "buy")
    return require(orders[0], "full", "buy")
