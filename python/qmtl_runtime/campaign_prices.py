"""Identify the common valuation quote without changing any order's posting order."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal

from .campaign_store import File, retained


@dataclass(frozen=True, slots=True)
class Source:
    feed: str
    market: str
    session: str


@dataclass(frozen=True, slots=True)
class Quote:
    source: Source
    seq: int
    at_ms: int
    bid: int
    ask: int

    @classmethod
    def posted(cls, file: File, posting: list) -> Quote:
        """A sealed posting names its own 1-based simulation frame, including automatic timers."""
        frame, kind, bid = posting
        rows = file.evidence["report"]["simulation"]["rows"]
        retained(kind == "mark" and 1 <= frame <= len(rows))
        event = rows[frame - 1]["event"]
        load = file.evidence["binding"]["load"]
        retained(event["type"] == "quote" and event["market"] == load["market"])
        retained(event["bid"] == bid and bid > 0)
        source = Source(load["feed"], event["market"], event["session"])
        return cls(source, event["seq"], event["at"][0], bid, event["ask"])

    def describe(self, origin: Literal["recorded", "opening"]) -> dict:
        return dict(
            origin=origin,
            feed=self.source.feed,
            market=self.source.market,
            session=self.source.session,
            seq=self.seq,
            at_ms=self.at_ms,
        )


class Hold(Enum):
    INCOMPARABLE = "incomparable_source"
    CONFLICT = "conflicting_quote"


def latest(quotes: list[Quote]) -> Quote | Hold:
    """Compare source payloads, ignoring receipt and application times at each consumer."""
    if len({q.source for q in quotes}) != 1:
        return Hold.INCOMPARABLE
    distinct = {q.seq: q for q in quotes}
    if any(distinct[q.seq] != q for q in quotes):
        return Hold.CONFLICT
    return distinct[max(distinct)]
