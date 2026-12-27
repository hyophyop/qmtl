"""Bind durable decisions to the same slot, program, input, build and run.

The job digest already covers subject, run, build and the full normalized plan.
A digest detects torn or mixed data. Authority always comes from WorldService.
"""

from __future__ import annotations

import hashlib

from .private_state import declared, matches, unit
from .recording import fingerprint
from .transport import LIMIT, Failure, decode, encode, fields


def broken():
    return Failure("recovery_required", stage="recorded_prefix")


def prefix(digest: str, rows: list[dict]) -> str:
    if rows and "private" in rows[0]:
        return fingerprint(["transitions@1", digest, rows])
    return fingerprint(rows)


class Transitions:
    """Incrementally encode ["transitions@1",digest,[...]] for private frames.

    Only the append path uses this. Reads and recovery independently encode
    the complete list. A fresh hash is seeded from verified rows on resume.
    """

    def __init__(self, digest: str, verified: list[dict]):
        empty = encode(["transitions@1", digest, []])
        self._hash = hashlib.sha256(empty[:-2])
        self._size = len(empty)
        self._separator = b""
        for row in verified:
            self._feed(encode(row))

    def _feed(self, row: bytes):
        self._size += len(self._separator) + len(row)
        if self._size > LIMIT:
            raise Failure("message_limit")
        self._hash.update(self._separator)
        self._hash.update(row)
        self._separator = b","

    def append(self, row: bytes) -> str:
        self._feed(row)
        current = self._hash.copy()
        current.update(b"]]")
        return current.hexdigest()


def checkpoint(digest: str, state: dict, rows: list[dict]) -> dict:
    marker = prefix(digest, rows)
    final = {"state": state, "prefix": marker}
    if "private" in state:
        if type(state.get("schema")) is not int or state["schema"] != 1:
            raise broken()
        private = fields(state["private"], {"version", "values"})
        if (
            type(private["version"]) is not int
            or private["version"] < 0
            or not isinstance(private["values"], dict)
            or not all(unit(v) is not None for v in private["values"].values())
        ):
            raise broken()
        if rows and encode(private) != encode(rows[-1].get("private")):
            raise broken()
        final["cut"] = fingerprint(["private@1", digest, marker, state])
    return final


def restore(raw: bytes, digest: str, rows: list[dict], *, strategy: dict | None = None) -> dict:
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
        if rows and ("private" in rows[0]) != ("private" in state):
            raise broken()
        if checkpoint(digest, state, rows) != final:
            raise broken()
        return state
    except (Failure, KeyError, TypeError, AttributeError, ValueError, IndexError):
        raise broken() from None
