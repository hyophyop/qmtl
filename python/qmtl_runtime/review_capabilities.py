"""Operator-owned review capabilities and their first consumers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .transport import Failure


class Capability(StrEnum):
    ALIGNMENT = "alignment"
    PARTIAL = "partial_quotes"
    OWNER = "attribution"
    LIMIT = "shared_limit"
    POLICY = "review_policy"

    @property
    def port(self) -> str:
        return {
            Capability.ALIGNMENT: "inputs.alignment",
            Capability.PARTIAL: "output.partial",
            Capability.OWNER: "orders.owner",
            Capability.LIMIT: "account.limit",
            Capability.POLICY: "review.policy",
        }[self]

    def consumer(self) -> dict:
        return {"capability": self.value, "port": self.port}


@dataclass(frozen=True, slots=True)
class ReviewCapabilities:
    enabled: frozenset[Capability] = frozenset(Capability)

    def __post_init__(self):
        if not isinstance(self.enabled, frozenset) or not all(
            isinstance(v, Capability) for v in self.enabled
        ):
            raise Failure("invalid_configuration", stage="review")

    @classmethod
    def read(cls, names) -> ReviewCapabilities:
        if isinstance(names, list) and all(isinstance(item, str) for item in names):
            try:
                enabled = frozenset(map(Capability, names))
            except ValueError:
                pass
            else:
                if len(enabled) == len(names):
                    return cls(enabled)
        raise Failure("invalid_configuration", stage="review")

    def wire(self) -> list[str]:
        return [item.value for item in Capability if item in self.enabled]

    def _review(self, strategy: dict) -> tuple[tuple[Capability, ...], Capability | None]:
        """Inspect an already validated strategy in the order its features are consumed."""
        op = strategy["decision"]["op"]
        partial = op in ("cross@1", "on_either@1")
        if not partial and op not in ("quotes@1", "compose@1", "handle@1"):
            return (), Capability.POLICY
        used = tuple(
            c
            for c in Capability
            if (c is not Capability.ALIGNMENT or len(strategy["markets"]) > 1)
            and (c is not Capability.PARTIAL or partial)
        )
        return used, next((c for c in used if c not in self.enabled), None)

    def missing(self, strategy: dict) -> Capability | None:
        return self._review(strategy)[1]

    def check(self, strategy: dict) -> list[dict]:
        used, missing = self._review(strategy)
        if missing:
            raise Failure("unsupported_capability", stage="review", context=missing.consumer())
        return [cap.consumer() for cap in used]
