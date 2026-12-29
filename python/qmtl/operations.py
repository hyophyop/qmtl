"""Convert closed arithmetic and handler functions to portable declarations.

The converter inspects syntax and the identity of names used by each body.
It never calls a supplied function or evaluates annotations.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from dataclasses import dataclass
from types import FunctionType
from typing import ClassVar, Generic, TypeVar

from qmtl_runtime.operation_rules import Port, Shape, Spec, fail, positive, signed

from .expressions import Expr, Minutes, refuse

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Ready(Generic[T]):
    value: T


@dataclass(frozen=True, slots=True)
class Missing:
    end: int
    reason: ClassVar[str] = "closed.minute"

    def __post_init__(self):
        signed(self.end, "handler")


Observed = Ready[T] | Missing


@dataclass(frozen=True, slots=True)
class Ticks:
    value: int

    def __post_init__(self):
        signed(self.value, "ticks")


@dataclass(frozen=True, slots=True)
class Full:
    order: tuple[Ticks, int] | None

    def __post_init__(self):
        if self.order is None:
            return
        if (
            type(self.order) is not tuple
            or len(self.order) != 2
            or not isinstance(self.order[0], Ticks)
        ):
            fail("type_mismatch", "buy")
        positive(self.order[1], "buy.lots")

    @classmethod
    def bid(cls, slot, price, size):
        if slot != "buy":
            fail("unauthorized_effect", "buy")
        return cls((price, size))

    @classmethod
    def empty(cls):
        return cls(None)


@dataclass(frozen=True, slots=True)
class Operation:
    spec: Spec

    def __post_init__(self):
        if not isinstance(self.spec, Spec):
            fail("type_mismatch", "operation")

    def __call__(self, *args):
        match self.spec.shape, args:
            case Shape.FLOOR, (Expr() as x,):
                return Expr("op", self.spec, x)
            case Shape.FLOOR, (Ticks(value),):
                return Ticks(self.spec.calculate([value]))
            case Shape.CONFIRM, (bool(previous), bool(eligible), Ticks(price)):
                argument = eligible
            case Shape.OBSERVED, (bool(previous), Ready(bool(ok)), Ticks(price)):
                argument = ["ready", ok]
            case Shape.OBSERVED, (bool(previous), Missing(end), Ticks(price)):
                argument = ["missing", Missing.reason, end]
            case _:
                fail("type_mismatch", self.spec.port)
        later, wanted = self.spec.calculate([previous, argument, price])
        return later, Full.empty() if wanted == ["empty"] else Full.bid(
            wanted[1], Ticks(wanted[2]), wanted[3]
        )

    def package(self):
        return {"semantic": self.spec.wire(), "checks": self.spec.vectors()}


@dataclass(frozen=True, slots=True)
class Registry:
    entries: tuple[Spec, ...]

    def __post_init__(self):
        if (
            type(self.entries) is not tuple
            or not all(isinstance(s, Spec) for s in self.entries)
            or len({s.key for s in self.entries}) != len(self.entries)
        ):
            fail("invalid_response", "registry")

    def _find(self, name, version, port):
        positive(version, "version")
        for spec in self.entries:
            if spec.key == (name, version):
                return Operation(spec.require(port))
        fail("no_artifact", port)

    def unary(self, name, version):
        return self._find(name, version, Port.EDGE)

    def handler(self, name, version):
        return self._find(name, version, Port.HANDLER)


def _bindings(values, names, at):
    if isinstance(values, dict):
        captured = values
        for name in captured:
            if not isinstance(name, str):
                refuse("invalid_port", at)
            if name not in names:
                refuse("invalid_port", name)
    elif isinstance(values, (list, tuple)):
        captured = {}
        for entry in values:
            match entry:
                case (str(name), value):
                    if name not in names:
                        refuse("invalid_port", name)
                    if name in captured:
                        refuse("duplicate_port", name)
                    captured[name] = value
                case _:
                    refuse("invalid_port", at)
    else:
        refuse("invalid_port", at)
    for name in names:
        if name not in captured:
            refuse("missing_port", name)
    return captured


def op(ref, inputs, params):
    """Resolve named operands without changing operand order or wire format."""
    if isinstance(ref, str):
        if ref in ("rangeTicks@1", "rangeTicks@2"):
            bars = _bindings(inputs, ("bars",), "inputs")["bars"]
            names = ("count", "max_age_ms") if ref == "rangeTicks@2" else ("count",)
            options = _bindings(params, names, "params")
            if not isinstance(bars, Minutes):
                refuse("type_mismatch", "range.bars")
            closed = bars.closed(options["count"])
            if ref == "rangeTicks@2":
                return closed.allow_previous(max_age_ms=options["max_age_ms"]).range_ticks()
            return closed.range_ticks()
        if ref in ("subtractTicks@1", "add@1", "ge@1", "le@1", "and@1"):
            operands = _bindings(inputs, ("lhs", "rhs"), "inputs")
            _bindings(params, (), "params")
            return Expr(ref, operands["lhs"], operands["rhs"])
        refuse("unsupported_operation", ref)
    if (
        not isinstance(ref, Operation)
        or params != {}
        or not isinstance(inputs, dict)
        or set(inputs) != {"delta"}
    ):
        fail("invalid_port", "edge")
    return ref(inputs["delta"])


def _handler_pattern(names, steps, observed, lots):
    previous, value, price = names
    reserved = {*names, "Full"}
    guard = ""
    ok = value
    if observed:
        if "isinstance" in names or "Missing" in names:
            fail("conflicting_write", "handler")
        reserved.update(("Missing", "isinstance"))
        match steps:
            case [ast.If(), ast.Assign(targets=[ast.Name(id=ok)]), *steps]:
                if ok in reserved:
                    fail("conflicting_write", "handler")
                reserved.add(ok)
            case _:
                fail("unsupported_operation", "handler")
        guard = (
            f"if isinstance({value}, Missing):\n    return False, Full.empty()\n"
            f"{ok} = {value}.value\n"
        )
    match steps:
        case [ast.Assign(targets=[ast.Name(id=target)]), ast.Return()]:
            if target in reserved:
                fail("conflicting_write", "handler")
        case _:
            fail("unsupported_operation", "handler")
    return (
        f"{guard}{target} = Full.bid('buy', {price}, {lots}) if {previous} and {ok} else Full.empty()\n"
        f"return {ok}, {target}"
    )


_DEPENDENCIES = {
    Shape.FLOOR: (("Ticks", Ticks),),
    Shape.CONFIRM: (("Full", Full),),
    Shape.OBSERVED: (("Full", Full), ("Missing", Missing), ("isinstance", isinstance)),
}


def _resolve(fn, name):
    # A captured but empty cell is unbound. It cannot fall back to the module.
    captured = fn.__code__.co_freevars
    if name in captured:
        try:
            return fn.__closure__[captured.index(name)].cell_contents
        except ValueError:
            return None
    # A dict subclass can execute code on lookup and change its answer on each call.
    namespace = fn.__globals__
    if type(namespace) is not dict:
        return None
    if name in namespace:
        return namespace[name]
    scope = fn.__builtins__
    return scope.get(name) if type(scope) is dict else None


def _same_syntax(actual, expected):
    """Compare syntax fields without source locations or two full tree dumps."""
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, ast.AST):
        for field in expected._fields:
            if not _same_syntax(getattr(actual, field), getattr(expected, field)):
                return False
        return True
    if isinstance(expected, list):
        if len(actual) != len(expected):
            return False
        return all(_same_syntax(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _body(fn):
    if (
        type(fn) is not FunctionType
        or type(fn.__dict__) is not dict
        or "__wrapped__" in fn.__dict__
    ):
        fail("unsupported_operation", "source")
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (TypeError, OSError, ValueError, SyntaxError):
        fail("unsupported_operation", "source")
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        fail("unsupported_operation", "source")
    declaration = tree.body[0]
    args = declaration.args
    if (
        args.vararg
        or args.kwarg
        or args.kwonlyargs
        or args.defaults
        or args.posonlyargs
        or not declaration.returns
        or any(not a.annotation for a in args.args)
    ):
        fail("type_mismatch", "signature")
    kinds = [ast.unparse(a.annotation) for a in args.args]
    names = [a.arg for a in args.args]
    returns = ast.unparse(declaration.returns)
    module = ast.Module(body=declaration.body, type_ignores=[])
    numbers = [
        node.value
        for node in ast.walk(module)
        if isinstance(node, ast.Constant) and type(node.value) is int
    ]
    if len(numbers) != 1:
        fail("unsupported_operation", "body")
    n = positive(numbers[0], "parameter")
    if kinds == ["Ticks"] and returns == "Ticks":
        shape = Shape.FLOOR
        (x,) = names
        pattern = f"return Ticks({x}.value // {n})"
    elif (
        kinds in (["bool", "bool", "Ticks"], ["bool", "Observed[bool]", "Ticks"])
        and returns == "tuple[bool, Full]"
    ):
        observed = kinds[1] == "Observed[bool]"
        shape = Shape.OBSERVED if observed else Shape.CONFIRM
        pattern = _handler_pattern(names, declaration.body, observed, n)
    else:
        fail("type_mismatch", "signature")
    for symbol, original in _DEPENDENCIES[shape]:
        if symbol in names or _resolve(fn, symbol) is not original:
            fail("unsupported_operation", "source")
    if not _same_syntax(module, ast.parse(pattern)):
        fail("unsupported_operation", "body")
    return shape, n


def operation(name: str, *, version: int):
    def declare(fn):
        kind, n = _body(fn)
        return Operation(Spec(name, version, kind, n))

    return declare
