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
