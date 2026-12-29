"""Private state units shared by the recorder and client-only readers."""

from __future__ import annotations

from typing import Literal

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
    if decision["op"] == "handle@1":
        name, seed = decision["state"]
        if type(seed) is not bool:
            raise ValueError("invalid handler state")
        return {name: seed}
    updates = decision.get("updates", ())
    result = {name: seed for name, seed, _ in updates}
    if len(result) != len(updates):
        raise ValueError("duplicate state declaration")
    return result


def declared(strategy: dict) -> dict[str, Unit]:
    result = {}
    for name, seed in seeds(strategy).items():
        kind = unit(seed)
        if kind is None:
            raise ValueError("invalid state declaration")
        result[name] = kind
    return result


def matches(expected: dict[str, Unit], state: dict | None) -> bool:
    if state is None:
        return not expected
    values = state.get("values")
    return (
        isinstance(values, dict)
        and len(values) == len(expected)
        and all(unit(values.get(k)) == kind for k, kind in expected.items())
    )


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
        units = declared(strategy)
        previous = seeds(strategy)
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
