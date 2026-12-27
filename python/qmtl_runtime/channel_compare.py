"""Compare two unprivileged trials without combining their observation clocks."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest

from .channel_codec import Channel, check
from .channel_replay import Arrival, Feed, Trail
from .transport import natural


@dataclass(frozen=True, slots=True)
class SourceBytes:
    """An ordered, length-delimited input. Timing data must name the same input."""

    feed: Feed
    count: int
    size: int
    digest: str
    generations: str

    def __post_init__(self):
        check(isinstance(self.feed, Feed))
        check(natural(self.size) >= natural(self.count) > 0)
        for digest in (self.digest, self.generations):
            check(isinstance(digest, str) and len(digest) == 64)
            check(all(ch in "0123456789abcdef" for ch in digest))

    @classmethod
    def identify(cls, feed: Feed, frames: tuple[Arrival, ...]) -> SourceBytes:
        check(isinstance(feed, Feed) and isinstance(frames, tuple))
        digest, generations = sha256(), sha256()
        total = 0
        for frame in frames:
            check(isinstance(frame, Arrival))
            check(frame.session == feed.session, "wrong_scope")
            length = len(frame.raw)
            total += length
            digest.update(length.to_bytes(4, "little"))
            digest.update(frame.raw)
            generations.update(frame.generation.to_bytes(8, "little"))
        return cls(feed, len(frames), total, digest.hexdigest(), generations.hexdigest())


@dataclass(frozen=True, slots=True)
class DecodeCosts:
    """Costs supplied by a caller, including any crossing of the language boundary."""

    source: SourceBytes
    parse_ns: int
    normalize_ns: int
    copy_ns: int
    copied_bytes: int

    def __post_init__(self):
        check(isinstance(self.source, SourceBytes))
        for value in (self.parse_ns, self.normalize_ns, self.copy_ns, self.copied_bytes):
            natural(value)

    def delta(self, baseline: DecodeCosts) -> dict[str, int]:
        check(isinstance(baseline, DecodeCosts) and self.source == baseline.source, "wrong_scope")
        return {
            key: getattr(self, key) - getattr(baseline, key)
            for key in ("parse_ns", "normalize_ns", "copy_ns", "copied_bytes")
        }


def _pair(a: Trail, b: Trail, first: Channel, second: Channel):
    check(a.feed.channel is first and b.feed.channel is second, "wrong_scope")
    check(a.feed.market == b.feed.market and a.feed.session == b.feed.session, "wrong_scope")


def spot_pairs(json_trail: Trail, sbe_trail: Trail) -> dict:
    """Identity is venue session, symbol and update ID. Arrival ties are independent."""
    _pair(json_trail, sbe_trail, Channel.JSON, Channel.SBE)
    a = {row.book.update: row for row in json_trail.selected}
    b = {row.book.update: row for row in sbe_trail.selected}
    common = sorted(a.keys() & b.keys())
    return dict(
        same=[k for k in common if a[k].book == b[k].book],
        tied=[k for k in common if a[k].received_us == b[k].received_us],
        only_json=sorted(a.keys() - b.keys()),
        only_sbe=sorted(b.keys() - a.keys()),
        conflict=[k for k in common if a[k].book != b[k].book],
    )


def predict_pairs(top: Trail, full: Trail) -> dict:
    """Pair observations by position only. A matching projection proves no event identity."""
    _pair(top, full, Channel.TOP, Channel.FULL)
    matches = []
    for a, b in zip_longest(top.selected, full.selected):
        matches.append(a is not None and b is not None and a.top == b.top)
    return dict(
        same_source_events=0,
        same_top_projection=matches,
        same_depth=[False] * len(matches),
        top_source_time_us=[row.source_us for row in top.selected],
        full_source_time_us=[row.source_us for row in full.selected],
    )
