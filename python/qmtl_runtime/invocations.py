"""A response only has meaning at the exact cut which requested it.

The kernel's first pass is a pure proposal. The owner independently computes
the portable recipe. Neither pass is a commitment or a measured duration.
"""

from __future__ import annotations

from dataclasses import dataclass

from .operation_rules import Shape, Spec, fail, signed
from .transport import Failure, decode, encode, fields, identifier, natural

FIELDS = frozenset(
    {
        "key",
        "run",
        "program",
        "build",
        "operation",
        "cut",
        "arguments",
        "scope",
        "opened",
        "deadline",
    }
)


@dataclass(frozen=True, slots=True, init=False)
class Pending:
    key: str
    request: bytes
    expected: bytes
    operation: Spec
    arguments: tuple[int | bool | tuple, ...]
    opened: int
    deadline: int

    @classmethod
    def read(cls, raw):
        return cls(raw)

    def __init__(self, raw):
        fields(raw, FIELDS)
        for key in ("key", "run", "program", "build"):
            identifier(raw[key])
        cut = fields(raw["cut"], {"event", "position", "input", "lineage", "state"})
        natural(cut["state"])
        natural(cut["event"])
        if not natural(cut["position"]):
            fail("invalid_input", "position")
        identifier(cut["lineage"])
        identifier(cut["input"])
        scope = raw["scope"]
        operation = Spec.read(raw["operation"])
        if not isinstance(scope, str):
            fail("unauthorized_effect", "scope")
        market, _, slot = scope.rpartition(".")
        if slot != "buy" and not (slot == "target" and operation.shape is Shape.FLOOR):
            fail("unauthorized_effect", "scope")
        identifier(market)
        opened = signed(raw["opened"], "opened")
        deadline = signed(raw["deadline"], "deadline")
        if deadline < opened:
            fail("invalid_time", "deadline")
        if not isinstance(raw["arguments"], list):
            fail("type_mismatch", operation.port)
        expected = operation.calculate(raw["arguments"])
        object.__setattr__(self, "key", raw["key"])
        object.__setattr__(self, "request", encode(raw))
        object.__setattr__(self, "expected", encode(expected))
        object.__setattr__(self, "operation", operation)
        arguments = tuple(tuple(v) if isinstance(v, list) else v for v in raw["arguments"])
        object.__setattr__(self, "arguments", arguments)
        object.__setattr__(self, "opened", opened)
        object.__setattr__(self, "deadline", deadline)

    def _timely(self, when):
        return type(when) is int and self.opened <= when <= self.deadline

    def _evidence(self, when):
        return dict(
            key=self.key,
            operation=self.operation.wire(),
            arguments=[list(v) if isinstance(v, tuple) else v for v in self.arguments],
            result=decode(self.expected),
            received=when,
        )

    def verifies(self, record):
        """Check stored evidence against this independently reconstructed request."""
        if not isinstance(record, dict):
            return False
        when = record.get("received")
        return self._timely(when) and encode(record) == encode(self._evidence(when))

    def receive(self, reply):
        try:
            fields(reply, FIELDS | {"received", "result"})
            when = reply["received"]
            if (
                self._timely(when)
                and encode({k: reply[k] for k in FIELDS}) == self.request
                and encode(reply["result"]) == self.expected
            ):
                return Accepted(self, when)
        except Failure:
            pass
        return self


@dataclass(frozen=True, slots=True)
class Accepted:
    pending: Pending
    received: int

    def evidence(self):
        return self.pending._evidence(self.received)

    def receive(self, reply):
        return self
