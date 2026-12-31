"""Validate only the fields exposed by a recorded comparison."""

import re

from .private_state import Unit, continuous, reported, unit
from .transport import IDENTIFIER, Failure

_NAME = re.compile(r"[0-9a-zA-Z_-]{1,80}")


def name(value):
    return isinstance(value, str) and _NAME.fullmatch(value) is not None


def tick(value):
    return type(value) is int and -(1 << 63) <= value < 1 << 63


def count(value):
    return type(value) is int and 0 <= value < 1 << 64


def positive(value):
    return count(value) and value > 0


def flag(value):
    return type(value) is bool


def triple(value):
    return isinstance(value, list) and len(value) == 3 and all(map(tick, value))


_EVENTS = {
    "quote": dict(market=name, session=name, seq=positive, bid=tick, ask=tick),
    "bar": dict(market=name, revision=positive, final=flag, hlc=triple),
    "standing": dict(market=name, order=name, price=tick, lots=positive),
    "fill": dict(market=name, order=name, id=name, lots=positive, conditional=flag),
    "timer": dict(id=positive),
    "cancel_final": dict(id=name, cumulative=count),
    "signal": dict(version=positive, ticks=tick, expires=tick),
    "restore": {},
    "advance": {},
}


def _fields(value, schema):
    for key, test in schema.items():
        if not test(value[key]):
            return False
    return True


def position(item):
    e = item["event"]
    kind, at = e["type"], e["at"]
    if not (
        flag(item["automatic"])
        and (not item["automatic"] or kind == "timer")
        and triple(at)
        and at[0] <= at[1] <= at[2]
    ):
        return False
    schema = _EVENTS[kind]
    extra = 0
    if kind == "quote" and "sizes" in e:
        sizes = e["sizes"]
        if not isinstance(sizes, list) or len(sizes) != 2 or not all(map(count, sizes)):
            return False
        extra = 1
    if len(e) != len(schema) + 2 + extra or not _fields(e, schema):
        return False
    if kind == "quote":
        return e["bid"] <= e["ask"]
    if kind == "bar":
        high, low, close = e["hlc"]
        return at[0] % 60000 == 0 and low <= close <= high
    if kind == "signal":
        return e["expires"] > at[0]
    if kind == "standing":
        return e["order"].startswith("P")
    return kind != "advance" or at[0] == at[2]


_SKIPS = {
    "no_trigger",
    "duplicate",
    "outdated",
    "superseded",
    "unconfirmed",
    "restored",
    "standing",
    "confirmed",
}
_INTENTS = {
    "bid": dict(market=name, bid=tick, lots=positive, partial=flag),
    "target": dict(market=name, target=count),
    "empty": dict(market=name),
    "withdraw": dict(market=name),
    "unchanged": {},
    "unavailable": dict(
        reason=lambda v: isinstance(v, str) and bool(v), missing=lambda v: v is None or tick(v)
    ),
}


def decision(value: dict, outputs: dict[str, Unit]) -> bool:
    fields = len(value) - int("outputs" in value)
    return _decision(value, fields) and reported(outputs, value)


def _decision(value, size):
    intent = value["intent"]
    if value["judged"] is False:
        return intent in _SKIPS and size == 2
    if value["judged"] is not True or intent not in _INTENTS:
        return False
    schema = _INTENTS[intent]
    return size == len(schema) + 2 and _fields(value, schema)


def private(value):
    if value is None:
        return True
    slots = value["values"]
    return (
        len(value) == 2
        and count(value["version"])
        and isinstance(slots, dict)
        and (slots or value["version"] != 0)
        and all(IDENTIFIER.fullmatch(k) and unit(v) is not None for k, v in slots.items())
    )


def command(value):
    if value is None:
        return True
    if not (isinstance(value, list) and len(value) >= 3 and name(value[0]) and name(value[2])):
        return False
    match value:
        case [_, "cancel", _]:
            return True
        case [_, "amend", _, price]:
            return tick(price)
        case [_, "new", _, price, size]:
            return tick(price) and positive(size)
    return False


def same_command(item, listed):
    """One legal command and its exact JSON counterpart, never a null placeholder."""
    if item is None or item != listed or not command(item):
        return False
    # Only numeric fields can compare equal across JSON types (1, 1.0, true).
    for number in listed[3:]:
        if type(number) is not int:
            return False
    return True


COMMANDS = {"evaluate": "hypothetical", "simulate": "simulated"}


def action_of(receipt: dict) -> str:
    action = receipt["action"]
    if receipt["world"] != "paper" or action not in COMMANDS:
        raise Failure("wrong_scope", stage="compare")
    return action


def identity(receipt: dict) -> dict:
    action = action_of(receipt)
    return dict(
        run=receipt["run"],
        request_id=receipt["request_id"],
        graph=receipt["graph"],
        input=receipt["plan"]["input"],
        action=action,
        commands=COMMANDS[action],
    )


_DECISION = ("judged", "intent", "market", "target", "bid", "lots", "partial", "reason", "missing")


def project_decision(row):
    return {key: row[key] for key in _DECISION if key in row}


def project_private(row):
    value = row.get("private")
    if (
        isinstance(value, dict)
        and type(value.get("version")) is int
        and value["version"] == 0
        and len(value) == 2
        and value.get("values") == {}
    ):
        return None
    return value


def observation(row):
    """Validate the recorded event and only the fields that describe its decision."""
    return position(row) and _decision(row, len(row.keys() & _DECISION))


def valid_row(row):
    try:
        return observation(row) and private(project_private(row)) and command(row["command"])
    except (KeyError, TypeError):
        return False


def valid_history(strategy, rows):
    """The state transition already checks every snapshot against its declared units."""
    try:
        for row in rows:
            if not observation(row) or not command(row["command"]):
                return False
    except (KeyError, TypeError):
        return False
    return continuous(strategy, rows)
