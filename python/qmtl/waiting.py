"""Bound observations of an accepted run. No scheduling or transport in this policy."""

from __future__ import annotations

import math
from dataclasses import dataclass

from qmtl_runtime.transport import Failure

_PHASES = ("accepted", "committed", "propagated", "reconciled")
_SECOND = 1_000_000_000


@dataclass(frozen=True, slots=True, init=False)
class Wait:
    request_id: str
    run: str
    stage: str | None
    deadline_ns: int | None  # None means one fresh sample under the transport limit.

    def __init__(self, request_id: str, run: str, timeout: float, stage: str | None, now_ns: int):
        if (
            type(timeout) not in (float, int)
            or not 0 <= timeout <= 2**53
            or not math.isfinite(timeout)
            or stage is not None
            and (type(stage) is not str or stage not in _PHASES)
        ):
            raise Failure("invalid_input", stage="wait")
        deadline = None if timeout == 0 else now_ns + math.ceil(timeout * _SECOND)
        object.__setattr__(self, "request_id", request_id)
        object.__setattr__(self, "run", run)
        object.__setattr__(self, "stage", stage)
        object.__setattr__(self, "deadline_ns", deadline)

    def expired(self) -> Failure:
        return Failure(
            "timeout", stage="wait", context={"request_id": self.request_id, "run": self.run}
        )

    def remaining(self, now_ns: int) -> float | None:
        if self.deadline_ns is None:
            return None
        left = self.deadline_ns - now_ns
        if left <= 0:
            raise self.expired()
        return left / _SECOND

    def delay(self, progress: dict, now_ns: int) -> float | None:
        """Return None for a checked observation, or the interval before checking again."""
        left = self.remaining(now_ns)
        if (
            progress["complete"]
            or progress["state"] not in _PHASES
            or self.stage is not None
            and progress["stage"] in _PHASES
            and _PHASES.index(progress["stage"]) >= _PHASES.index(self.stage)
        ):
            return None
        if left is None:
            raise self.expired()
        return min(0.05, left)
