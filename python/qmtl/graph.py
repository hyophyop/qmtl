"""A versioned declaration, independent of client, host and session."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from collections.abc import Iterable

from qmtl_runtime.transport import Failure


class Field(StrEnum):
    ASK = "ask"
    BID = "bid"


@dataclass(frozen=True, slots=True, init=False)
class Tags:
    values: tuple[str, ...]

    def __init__(self, values: Iterable[str]):
        if isinstance(values, (str, bytes)):
            raise Failure("invalid_tags", stage="graph")
        try:
            values = tuple(values)
        except TypeError:
            raise Failure("invalid_tags", stage="graph") from None
        if not values or any(
            not isinstance(s, str) or s.strip() != s or not 1 <= len(s) <= 80 for s in values
        ):
            raise Failure("invalid_tags", stage="graph")
        object.__setattr__(self, "values", tuple(sorted(set(values))))


@dataclass(frozen=True, slots=True)
class PublishDemo:
    tags: Tags

    def __post_init__(self):
        if not isinstance(self.tags, Tags):
            raise Failure("invalid_tags", stage="graph")

    def wire(self) -> dict:
        return {
            "ir": 1,
            "source": {
                "op": "market@1",
                "provider": "demo",
                "instrument": "BTC",
                "type": "quote_ticks",
            },
            "output": {"op": "publish@1", "tags": list(self.tags.values), "storage": "questdb@1"},
        }


@dataclass(frozen=True, slots=True)
class ObserveThree:
    tags: Tags
    lhs: Field = Field.ASK
    rhs: Field = Field.BID

    def __post_init__(self):
        if not isinstance(self.tags, Tags):
            raise Failure("invalid_tags", stage="graph")
        if not isinstance(self.lhs, Field) or not isinstance(self.rhs, Field):
            raise Failure("invalid_source_port", stage="graph")

    def wire(self) -> dict:
        return {
            "ir": 1,
            "source": {
                "op": "tag_query@1",
                "type": "quote_ticks",
                "tags": list(self.tags.values),
                "match": "all",
                "membership": "fixed",
                "expect": "one",
            },
            "output": {
                "op": "observe@1",
                "spread": {
                    "op": "subtract_ticks@1",
                    "ports": [["lhs", self.lhs.value], ["rhs", self.rhs.value]],
                },
                "mean": {"op": "mean@1", "input": "spread", "last": 3},
            },
        }


DataDag = PublishDemo | ObserveThree
