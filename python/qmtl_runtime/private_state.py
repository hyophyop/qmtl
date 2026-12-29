"""Private state units shared by the recorder and client-only readers."""

from __future__ import annotations

from typing import Literal

from .transport import IDENTIFIER

Unit = Literal["bool", "ticks", "lots"]


def unit(value: object) -> Unit | None:
    if type(value) is bool:
        return "bool"
    if isinstance(value, list) and len(value) == 2:
        kind, n = value
        if kind in ("ticks", "lots") and type(n) is int and -(1 << 63) <= n < 1 << 63:
            return kind
    return None


def seeds(strategy: dict) -> dict:
    """Use only the checked plan. A handler has one implicit boolean slot."""
    decision = strategy["decision"]
    op = decision["op"]
    if not isinstance(op, str):
        raise ValueError("invalid decision")
    if op == "handle@1":
        name, seed = decision["state"]
        if type(seed) is not bool:
            raise ValueError("invalid handler state")
        return {name: seed}
    updates = decision.get("updates", [])
    if not isinstance(updates, list):
        raise ValueError("invalid updates")
    result = {}
    for entry in updates:
        if not isinstance(entry, list):
            raise ValueError("invalid update")
        name, seed, _ = entry
        if name in result:
            raise ValueError("duplicate state declaration")
        result[name] = seed
    return result


def _units(initial: dict) -> dict[str, Unit]:
    result = {}
    for name, seed in initial.items():
        kind = unit(seed)
        if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or kind is None:
            raise ValueError("invalid state declaration")
        result[name] = kind
    return result


def declared(strategy: dict) -> dict[str, Unit]:
    return _units(seeds(strategy))


def matches(expected: dict[str, Unit], state: dict | None) -> bool:
    if state is None:
        return not expected
    values = state.get("values")
    if not isinstance(values, dict) or len(values) != len(expected):
        return False
    for name, kind in expected.items():
        if unit(values.get(name)) != kind:
            return False
    return True


def continuous(strategy: dict, rows: list[dict]) -> bool:
    """Start at the declared seeds. Each row retains the entire state or advances once."""
    try:
        if not rows:
            return True
        ir = strategy["ir"]
        if type(ir) is not int or ir not in (2, 3):
            return False
        if ir == 2:
            return all("private" not in row for row in rows)
        previous = seeds(strategy)
        units = _units(previous)
        version = 0
        for row in rows:
            current = row["private"]
            if not isinstance(current, dict) or len(current) != 2 or not matches(units, current):
                return False
            number = current["version"]
            values = current["values"]
            if type(number) is not int:
                return False
            if number == version:
                if values != previous:
                    return False
            elif number != version + 1 or not units:
                return False
            version, previous = number, values
    except (KeyError, TypeError, AttributeError, ValueError, IndexError):
        return False
    return True
