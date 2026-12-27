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
class Expected:
    """Validated invocation and the only committed value it may produce."""

    key: str
    receipt: bytes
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
        receipt = dict(
            key=raw["key"],
            operation=operation.wire(),
            arguments=raw["arguments"],
            result=operation.calculate(raw["arguments"]),
        )
        object.__setattr__(self, "key", raw["key"])
        object.__setattr__(self, "receipt", encode(receipt))
        object.__setattr__(self, "opened", opened)
        object.__setattr__(self, "deadline", deadline)

    def _timely(self, when):
        return type(when) is int and self.opened <= when <= self.deadline

    def verifies(self, record):
        """Compare the pinned call and result. Only the response time can vary."""
        if not isinstance(record, dict):
            return False
        receipt = record.copy()
        return self._timely(receipt.pop("received", None)) and encode(receipt) == self.receipt


@dataclass(frozen=True, slots=True, init=False)
class Pending(Expected):
    """Only outstanding calls need the full canonical request for an echoed reply."""

    request: bytes

    def __init__(self, raw):
        Expected.__init__(self, raw)
        object.__setattr__(self, "request", encode(raw))

    def receive(self, reply):
        try:
            fields(reply, FIELDS | {"received", "result"})
            when = reply["received"]
            if (
                self._timely(when)
                and encode({k: reply[k] for k in FIELDS}) == self.request
                and encode({k: reply[k] for k in ("key", "operation", "arguments", "result")})
                == self.receipt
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
        return dict(decode(self.pending.receipt), received=self.received)

    def receive(self, reply):
        return self
