"""Closed calculation descriptions shared by both sides of the SDK boundary."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum
from typing import NoReturn

from .transport import Failure, encode, identifier


class Port(StrEnum):
    EDGE = "edge"
    HANDLER = "handler"


class Shape(StrEnum):
    FLOOR = "floor_div"
    CONFIRM = "confirm_bid"
    OBSERVED = "confirm_observed"


def fail(code: str, port: str) -> NoReturn:
    raise Failure(code, stage="operation", context={"port": port})


def signed(n, port: str) -> int:
    if type(n) is not int or not -(1 << 63) <= n < 1 << 63:
        fail("type_mismatch", port)
    return n


def positive(n, port: str) -> int:
    if signed(n, port) <= 0:
        fail("invalid_size", port)
    return n


@dataclass(frozen=True, slots=True, order=True)
class Spec:
    name: str
    version: int
    shape: Shape
    parameter: int

    def __post_init__(self):
        if not isinstance(self.name, str) or self.name.count(".") != 1:
            fail("invalid_port", "operation")
        for part in self.name.split("."):
            identifier(part)
        positive(self.version, "version")
        if not isinstance(self.shape, Shape):
            fail("unsupported_operation", "shape")
        positive(self.parameter, "parameter")

    @property
    def key(self):
        return (self.name, self.version)

    @property
    def port(self):
        return Port.EDGE if self.shape is Shape.FLOOR else Port.HANDLER

    def wire(self) -> list:
        return [self.name, self.version, self.shape.value, self.parameter]

    @classmethod
    def read(cls, raw):
        if not isinstance(raw, list) or len(raw) != 4:
            fail("invalid_input", "operation")
        name, version, shape, n = raw
        try:
            kind = Shape(shape)
        except (TypeError, ValueError):
            fail("unsupported_operation", "shape")
        return cls(name, version, kind, n)

    def require(self, port: Port):
        if self.port is not port:
            fail("type_mismatch", port)
        return self

    def calculate(self, args: list):
        """Independent verifier for the portable program, with no ambient state."""
        match self.shape, args:
            case Shape.FLOOR, [delta]:
                return signed(delta, "delta") // self.parameter
            case Shape.CONFIRM, [bool(previous), bool(eligible), price]:
                pass
            case Shape.OBSERVED, [bool(previous), list(observation), price]:
                match observation:
                    case ["ready", bool(eligible)]:
                        pass
                    case ["missing", "closed.minute", end]:
                        signed(end, self.port)
                        eligible = False
                    case _:
                        fail("type_mismatch", self.port)
            case _:
                fail("type_mismatch", self.port)
        tick = signed(price, "price")
        wanted = ["bid", "buy", tick, self.parameter] if previous and eligible else ["empty"]
        return [eligible, wanted]

    def binding(self):
        # Portable executable and verification suite are independent of the
        # subject's name/version. The receipt also pins both runtime binaries.
        encoded = encode(["portable@1", self.shape.value, self.parameter, self.vectors()])
        return {"semantic": self.wire(), "build": hashlib.sha256(encoded).hexdigest()}

    def vectors(self) -> list:
        if self.shape is Shape.FLOOR:
            arguments = [[x] for x in (-(1 << 63), -3, -1, 0, 1, 3, (1 << 63) - 1)]
        elif self.shape is Shape.OBSERVED:
            arguments = [
                [prev, arg, 4]
                for prev in (False, True)
                for arg in (["ready", False], ["ready", True], ["missing", "closed.minute", -60000])
            ]
        else:
            arguments = [[prev, ok, 4] for prev in (False, True) for ok in (False, True)]
        return [[args, self.calculate(args)] for args in arguments]


def used(strategy: dict):
    """Return the ordered consumers from the checked logical expression."""
    if strategy.get("ir") != 3:
        return ()
    decision = strategy["decision"]

    def visit(value):
        if not isinstance(value, list) or not value:
            return
        if value[0] == "op":
            yield Spec.read(value[1]).require(Port.EDGE)
            yield from visit(value[2])
        else:
            for part in value:
                if isinstance(part, list):
                    yield from visit(part)

    def operations():
        if decision["op"] == "handle@1":
            yield from visit(decision["inputs"])
            yield Spec.read(decision["handler"]).require(Port.HANDLER)
        else:
            for group in ("updates", "outputs"):
                for _, _, rhs in decision.get(group, ()):
                    yield from visit(rhs)
            yield from visit(decision["output"])

    return tuple(dict.fromkeys(operations()))
