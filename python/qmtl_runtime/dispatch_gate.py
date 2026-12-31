"""Logical send requests, a physical slot and the final read of that slot.

Only the account owner can consume authority. The route owner supplies a
short-lived preparation and no mutable request data crosses the wait.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .dispatch_path import Attempt
from .transport import Failure, decode, encode, fields, identifier, natural


def check(valid: bool):
    if not valid:
        raise Failure("invalid_input", stage="dispatch")


def ticks(value):
    check(type(value) is int and -(2**63) <= value < 2**63)


class Action(str, Enum):
    NEW = "new"
    AMEND = "amend"
    CANCEL = "cancel"


class Lane(str, Enum):
    NEW = "new"
    CANCEL = "cancel"
    SHARED = "shared"

    def allows(self, action: Action) -> bool:
        return self is Lane.SHARED or (self is Lane.CANCEL) == (action is Action.CANCEL)


@dataclass(frozen=True, slots=True)
class Intent:
    """Immutable proposal without a physical route or caller-supplied final time."""

    key: str
    body: bytes
    action: Action = field(init=False)
    command: str = field(init=False)
    order: str = field(init=False)
    deadline: int = field(init=False)

    @classmethod
    def request(cls, key, *, command, cut, version):
        return cls(key, encode(dict(command=command, cut=cut, version=version)))

    def __post_init__(self):
        identifier(self.key)
        check(isinstance(self.body, bytes))
        obj = fields(decode(self.body), {"cut", "command", "version"})
        check(encode(obj) == self.body)
        natural(obj["version"])
        cut = fields(obj["cut"], {"epoch", "deadline", "quote", "channel", "caught_up"})
        natural(cut["epoch"])
        check(type(cut["channel"]) is bool and type(cut["caught_up"]) is bool)
        if (source := cut["quote"]) is not None:
            check(isinstance(source, list) and len(source) == 2)
            identifier(source[0])
            natural(source[1])
        cmd = obj["command"]
        check(isinstance(cmd, dict))
        try:
            action = Action(cmd.get("action"))
        except ValueError:
            raise Failure("invalid_action", stage="dispatch") from None
        if action is Action.NEW:
            fields(cmd, {"action", "request"})
            order = fields(cmd["request"], {"id", "scope", "price", "quantity"}, {"side"})
            check(order.get("side", "buy") in ("buy", "sell"))
            check(isinstance(order["scope"], list) and len(order["scope"]) == 4)
            for part in order["scope"]:
                identifier(part)
            check(natural(order["quantity"]) > 0)
            ticks(order["price"])
            logical = target = identifier(order["id"])
        else:
            keys = {"action", "id", "order"}
            fields(cmd, keys | {"price"} if action is Action.AMEND else keys)
            if action is Action.AMEND:
                ticks(cmd["price"])
            logical = identifier(cmd["id"])
            target = identifier(cmd["order"])
        object.__setattr__(self, "command", logical)
        object.__setattr__(self, "order", target)
        object.__setattr__(self, "action", action)
        object.__setattr__(self, "deadline", natural(cut["deadline"]))

    def event(self, at: int) -> dict:
        return dict(type="send", at=natural(at), **decode(self.body))


@dataclass(frozen=True, slots=True)
class Prepared:
    intent: Intent
    attempt: Attempt
    expires_us: int

    def __post_init__(self):
        check(isinstance(self.intent, Intent) and isinstance(self.attempt, Attempt))
        check(self.intent.command == self.attempt.command)
        check(natural(self.expires_us) > 0)
        try:
            lane = Lane(self.attempt.pool)
        except ValueError:
            raise Failure("invalid_input", stage="dispatch") from None
        check(lane.allows(self.intent.action))


class Refusal(str, Enum):
    CHANGED = "slot_changed"
    EXPIRED = "preparation_expired"


@dataclass(frozen=True, slots=True)
class Current:
    """A single owner samples the live reservation and time after storage waits."""

    slot: Prepared | None
    now_us: int

    def __post_init__(self):
        check(self.slot is None or isinstance(self.slot, Prepared))
        natural(self.now_us)

    def refusal(self, prepared: Prepared) -> Refusal | None:
        if self.slot is not prepared:
            return Refusal.CHANGED
        if self.now_us >= prepared.expires_us:
            return Refusal.EXPIRED
        # The recording kernel owns the inclusive action deadline. Slot expiry
        # and grant expiry each have their own exclusive upper bound.
        return None
