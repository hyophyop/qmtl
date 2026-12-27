"""A portable identifier for one accepted paper run, independent of request files."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from hashlib import sha256

from qmtl_runtime.transport import IDENTIFIER, Failure

from .references import DIGEST

_PREFIX = "paper@1:"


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
    def _from_receipt(cls, receipt: dict) -> RunReference:
        raw = json.dumps(
            receipt, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True
        ).encode("utf-8")
        return cls(receipt["run"], sha256(raw).hexdigest())

    def __str__(self) -> str:
        return f"{_PREFIX}{self.run}:{self._digest}"
