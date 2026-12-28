"""Bind durable decisions to the same slot, program, input, build and run.

The job digest already covers subject, run, build and the full normalized plan.
A digest detects torn or mixed data. Authority always comes from WorldService.
"""

from __future__ import annotations

import hashlib
from dataclasses import InitVar, dataclass, field

from .private_state import declared, matches, seeds, unit
from .recording import fingerprint
from .transport import LIMIT, Failure, decode, encode, fields


def broken():
    return Failure("recovery_required", stage="recorded_prefix")


def prefix(digest: str, rows: list[dict]) -> str:
    if rows and "private" in rows[0]:
        return fingerprint(["transitions@1", digest, rows])
    return fingerprint(rows)


class Transitions:
    """Use the stored bytes for appends. Reads independently encode the full list."""

    def __init__(self, digest: str, verified: list[dict], *, private: bool):
        empty = encode(["transitions@1", digest, []]) if private else b"[]"
        self._end = b"]]" if private else b"]"
        self._hash = hashlib.sha256(empty[: -len(self._end)])
        self._size = len(empty)
        self._separator = b""
        for row in verified:
            self.append(encode(row))

    def append(self, row: bytes) -> None:
        size = self._size + len(self._separator) + len(row)
        if size > LIMIT:
            raise Failure("message_limit")
        self._hash.update(self._separator)
        self._hash.update(row)
        self._size = size
        self._separator = b","

    def marker(self) -> str:
        if not self._separator:
            return fingerprint([])
        current = self._hash.copy()
        current.update(self._end)
        return current.hexdigest()


def verify_history(strategy: dict, rows: list[dict]) -> None:
    """A write advances once. Holding the version must also retain every value."""
    if strategy.get("ir") != 3:
        if any("private" in row for row in rows):
            raise broken()
        return
    try:
        units = declared(strategy)
        previous = seeds(strategy)
        version = 0
        for row in rows:
            private = row["private"]
            if not isinstance(private, dict) or len(private) != 2 or not matches(units, private):
                raise broken()
            current = private["version"]
            values = private["values"]
            if type(current) is not int:
                raise broken()
            if current == version:
                if values != previous:
                    raise broken()
            elif current != version + 1 or not units:
                raise broken()
            version, previous = current, values
    except (KeyError, TypeError, AttributeError, ValueError, IndexError):
        raise broken() from None


@dataclass(frozen=True, slots=True)
class RecordedPrefix:
    """Evidence for exactly one read. Never take a marker supplied by the journal."""

    digest: str
    rows: InitVar[list[dict]]
    marker: str = field(init=False)
    last_private: bytes | None = field(init=False)
    count: int = field(init=False)

    def __post_init__(self, rows):
        if rows and ("private" in rows[0]) != ("private" in rows[-1]):
            raise broken()
        last = encode(rows[-1]["private"]) if rows and "private" in rows[-1] else None
        object.__setattr__(self, "last_private", last)
        object.__setattr__(self, "count", len(rows))
        object.__setattr__(self, "marker", prefix(self.digest, rows))

    def checkpoint(self, state: dict) -> dict:
        final = {"state": state, "prefix": self.marker}
        if "private" not in state:
            if self.last_private is not None:
                raise broken()
            return final
        if type(state.get("schema")) is not int or state["schema"] != 1:
            raise broken()
        private = fields(state["private"], {"version", "values"})
        if (
            type(private["version"]) is not int
            or not 0 <= private["version"] <= self.count
            or not isinstance(private["values"], dict)
            or not all(unit(v) is not None for v in private["values"].values())
        ):
            raise broken()
        if self.count and encode(private) != self.last_private:
            raise broken()
        final["cut"] = fingerprint(["private@1", self.digest, self.marker, state])
        return final

    def restore(self, raw: bytes, *, strategy: dict | None = None) -> dict:
        if not isinstance(raw, bytes):
            raise broken()
        try:
            final = fields(decode(raw), {"state", "prefix"}, {"cut"})
            state = final["state"]
            if not isinstance(state, dict):
                raise broken()
            if strategy is not None:
                needs_state = strategy.get("ir") == 3
                if needs_state != ("private" in state):
                    raise broken()
                if needs_state and not matches(declared(strategy), state["private"]):
                    raise broken()
            if self.checkpoint(state) != final:
                raise broken()
            return state
        except (Failure, KeyError, TypeError, AttributeError, ValueError, IndexError):
            raise broken() from None
