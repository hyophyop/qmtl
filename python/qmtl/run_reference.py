"""A portable identifier for one accepted paper run, independent of request files."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from hashlib import sha256

from qmtl_runtime.transport import IDENTIFIER, Failure

from .references import DIGEST

_PREFIX = "paper@1:"


_RECEIPT = json.JSONEncoder(
    ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True
)


def receipt_bytes(receipt: dict) -> bytes:
    """The same canonical UTF-8 bytes support refresh and portable comparison."""
    try:
        return _RECEIPT.encode(receipt).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise Failure("invalid_response", stage="reference") from None


@dataclass(frozen=True, slots=True)
class RunReference:
    """Save str(run.reference()) and reopen it through a currently authorized world."""

    run: str
    _digest: str = field(repr=False)

    def __post_init__(self):
        if not (
            isinstance(self.run, str)
            and IDENTIFIER.fullmatch(self.run)
            and isinstance(self._digest, str)
            and DIGEST.fullmatch(self._digest)
        ):
            raise Failure("invalid_input", stage="reference")

    @classmethod
    def parse(cls, text: str) -> RunReference:
        """Parse exactly one reference. No network or local request storage is needed."""
        if not isinstance(text, str) or len(text) > 153 or not text.startswith(_PREFIX):
            raise Failure("invalid_input", stage="reference")
        run, _, digest = text[len(_PREFIX) :].partition(":")
        return cls(run, digest)

    @classmethod
    def _from_bytes(cls, run: str, wire: bytes) -> RunReference:
        return cls(run, sha256(wire).hexdigest())

    def __str__(self) -> str:
        return f"{_PREFIX}{self.run}:{self._digest}"
