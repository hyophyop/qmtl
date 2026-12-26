"""Readiness is decided at observation time. Durations use a monotonic clock."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .transport import Failure


class Observation(Enum):
    WAITING = "waiting"
    READY = "ready"
    EXITED = "exited"


class Refusal(Enum):
    CANCELLED = "cancelled"
    EXITED = "startup_exited"
    TIMEOUT = "startup_timeout"


@dataclass(frozen=True, slots=True)
class Startup:
    stage: str
    deadline_ns: int

    @classmethod
    def started(cls, stage: str, now_ns: int) -> Startup:
        seconds = {"launcher": 120, "questdb": 45}.get(stage, 15)
        return cls(stage, now_ns + seconds * 1_000_000_000)

    def decide(self, now_ns: int, status: Observation, *, cancelled: bool) -> Observation | Refusal:
        if cancelled:
            return Refusal.CANCELLED
        if status is Observation.EXITED:
            return Refusal.EXITED
        if now_ns >= self.deadline_ns:
            return Refusal.TIMEOUT
        return status

    def remaining(self, now_ns: int, status: Observation, *, cancelled: bool = False) -> float:
        decision = self.decide(now_ns, status, cancelled=cancelled)
        if isinstance(decision, Refusal):
            raise Failure(decision.value, stage=self.stage)
        return (self.deadline_ns - now_ns) / 1_000_000_000
