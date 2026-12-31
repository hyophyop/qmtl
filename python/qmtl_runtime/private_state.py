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


def first_difference(left: dict, right: dict, item: dict | None) -> bool:
    """Check only what a nonempty aligned prefix and its first difference establish."""
    a, b = seeds(left), seeds(right)
    units_a, units_b = _units(a), _units(b)
    if item is None:
        return units_a == units_b
    row = item["row"]
    if row > 1 and units_a != units_b:
        return False

    def fits(state, initial, units):
        if state is None:
            return not units
        if not units or not isinstance(state, dict) or len(state) != 2:
            return False
        version = state.get("version")
        return (
            type(version) is int
            and 0 <= version <= row
            and matches(units, state)
            and (version != 0 or state["values"] == initial)
        )

    x, y = item["left"], item["right"]
    if not (fits(x, a, units_a) and fits(y, b, units_b)):
        return False
    if row == 1:
        return True
    # If the seeds differed, agreeing first and then diverging takes at least two writes.
    vx, vy = x["version"], y["version"]
    return abs(vx - vy) <= 1 and (max(vx, vy) > 1 or a == b)


def output_units(strategy: dict) -> dict[str, Unit]:
    decision = strategy["decision"]
    if "outputs" not in decision:
        return {}
    if type(strategy["ir"]) is not int or strategy["ir"] != 3 or decision["op"] != "compose@1":
        raise ValueError("invalid output owner")
    ports = decision["outputs"]
    if not isinstance(ports, list) or not 1 <= len(ports) <= 32:
        raise ValueError("invalid output list")
    units = {}
    for port in ports:
        if not isinstance(port, list):
            raise ValueError("invalid output declaration")
        key, kind, _ = port
        if (
            not isinstance(key, str)
            or not IDENTIFIER.fullmatch(key)
            or key == "buy"
            or key in units
            or kind not in ("bool", "ticks", "lots")
        ):
            raise ValueError("invalid output declaration")
        units[key] = kind
    return units


def _outcome(kind: Unit, value: object) -> bool:
    if not isinstance(value, list):
        return False
    match value:
        case ["emit", item]:
            return unit(item) == kind
        case ["unavailable", "alignment" | "quote", None]:
            return True
        case ["unavailable", "closed.minute", end]:
            return type(end) is int and -(1 << 63) <= end < 1 << 63
        case _:
            return False


def reported(outputs: dict[str, Unit], row: dict) -> bool:
    if (
        not outputs
        or row.get("judged") is False
        or row.get("intent") == "withdraw"
        or row.get("reason") == "stale_quote"
    ):
        return "outputs" not in row
    reported = row.get("outputs")
    return (
        row.get("judged") is True
        and isinstance(reported, dict)
        and len(reported) == len(outputs)
        and all(_outcome(kind, reported.get(key)) for key, kind in outputs.items())
    )


def continuous(strategy: dict, rows: list[dict]) -> bool:
    """Start at the declared seeds. Each row retains the entire state or advances once."""
    try:
        # A receipt may predate its first row. Older pending replies can omit the strategy.
        outputs = output_units(strategy) if "decision" in strategy else {}
        if not rows:
            return True
        ir = strategy["ir"]
        if type(ir) is not int or ir not in (2, 3):
            return False
        if ir == 2:
            return all("private" not in row and "outputs" not in row for row in rows)
        previous = seeds(strategy)
        units = _units(previous)
        version = 0
        for row in rows:
            if not reported(outputs, row):
                return False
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
