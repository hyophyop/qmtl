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


def declared(strategy: dict) -> dict[str, Unit]:
    """Read a checked plan, including the implicit state of a registered handler."""
    decision = strategy.get("decision", {})
    if decision.get("op") == "handle@1":
        return {decision["state"][0]: "bool"}
    result = {}
    for name, seed, _ in decision.get("updates", ()):
        kind = unit(seed)
        if kind is None or name in result:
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
