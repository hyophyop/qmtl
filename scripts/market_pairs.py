"""Paired, signed gains and fixed inputs for the independent processing trial."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from qmtl_runtime.market_socket import endpoint, parse_frame
from qmtl_runtime.market_stream import Quote
from qmtl_runtime.transport import Failure

from .latency_inputs import LOAD
from .latency_io import digest, wire
from .latency_metrics import distribution
from .market_capture import PROTOCOL


@dataclass(frozen=True, slots=True)
class Copy:
    path: int
    received: int
    checked: int
    order: int
    raw: bytes


@dataclass(slots=True)
class Event:
    quote: Quote
    copies: dict[int, Copy] = field(default_factory=dict)
    conflict: bool = False

    @property
    def identity(self):
        return self.quote.name, self.quote.update

    def first(self, subset) -> Copy | None:
        return min(
            (v for k, v in self.copies.items() if k in subset), key=lambda v: v.order, default=None
        )


def signed(reference: int, valid: list[Copy], winner: Copy) -> tuple[int, int]:
    return reference - min(p.received for p in valid), reference - winner.received


def read(data: dict, protocol: dict):
    names = tuple(protocol["symbols"])
    paths = protocol["subsets"][-1]
    if data["protocol"] != digest(PROTOCOL.read_bytes()) or data["endpoint"] != endpoint(names):
        raise ValueError("different protocol or market")
    if set(data["handshakes_us"]) != set(map(str, paths)):
        raise ValueError("missing opening path")
    if len(data["frames"]) > protocol["max_frames"] or (
        len(data["frames"]) < protocol["max_frames"]
        and data["elapsed_us"] != protocol["seconds"] * 1_000_000
    ):
        raise ValueError("incomplete interval")
    events = {}
    heads = {}
    stats = Counter()
    previous = -1
    measured = set()
    for order, (received, path, text, checked, result) in enumerate(data["frames"], 1):
        if (
            path not in paths
            or not previous <= received <= checked
            or received > data["elapsed_us"]
        ):
            raise ValueError("invalid receive order")
        previous = received
        payload = text.encode()
        stats["frames"] += 1
        stats["application_bytes"] += len(payload)
        try:
            q = parse_frame(payload, names)
        except Failure:
            if result != "invalid":
                raise ValueError("invalid frame claimed an event")
            stats["invalid"] += 1
            continue
        key = q.name, q.update
        event = events.setdefault(key, Event(q))
        if event.quote != q:
            event.conflict = True
        if path in event.copies:
            stats["repeated_on_path"] += 1
        else:
            event.copies[path] = Copy(path, received, checked, order, payload)
        last = heads.get(q.name, -1)
        if result == "selected":
            if q.update <= last or event.conflict:
                raise ValueError("unsupported advance")
            heads[q.name] = q.update
            measured.add(key)
        elif result == "duplicate" and q.update != last or result == "stale" and q.update >= last:
            raise ValueError("incorrect disposition")
        stats[result] += 1
    if stats["application_bytes"] != data["counters"]["bytes"] or len(measured) != data[
        "counters"
    ].get("selected", 0):
        raise ValueError("capture counter discrepancy")
    valid = [e for e in events.values() if not e.conflict]
    stats["conflicting_events"] = len(events) - len(valid)
    return valid, measured, dict(stats)


def chosen(events, subset):
    # Counterfactual subsets retain the recorded owner order, with removed paths
    # absent. They cannot establish the CPU cost of processing fewer copies.
    ranked = []
    for event in events:
        first = event.first(subset)
        if first:
            ranked.append((first.order, event, first))
    heads = {}
    winners = {}
    for _, event, first in sorted(ranked):
        name, u = event.identity
        if u > heads.get(name, -1):
            winners[event.identity] = first
            heads[name] = u
    return winners


def paired(events, reference, paths, subset):
    population = {e.identity: e for e in events}
    base = {k for k, e in population.items() if reference in e.copies}
    valid = {k for k, e in population.items() if e.copies.keys() & set(subset)}
    winners = chosen(events, subset)
    common = base & valid
    both = common & winners.keys()
    all_paths = {k for k in both if len(population[k].copies) == len(paths)}

    def compare(keys):
        earliest = []
        received = []
        checked = []
        for k in keys:
            e = population[k]
            origin = e.copies[reference].received
            best, actual = signed(
                origin, [c for i, c in e.copies.items() if i in subset], winners[k]
            )
            earliest.append(best)
            received.append(actual)
            checked.append(origin - winners[k].checked)

        def detail(gains):
            return {
                **distribution(gains),
                "negative": sum(t < 0 for t in gains),
                "positive": sum(t > 0 for t in gains),
                "min": min(gains, default=None),
            }

        return dict(
            earliest_us=detail(earliest), adopted_us=detail(received), checked_us=detail(checked)
        )

    return dict(
        paths=subset,
        reference_only=len(base - valid),
        subset_only=len(valid - base),
        common=len(common),
        unselected_common=len(common - both),
        selected=len(winners),
        wins=dict(Counter(str(v.path) for v in winners.values())),
        paired=compare(both),
        complete_paths=compare(all_paths),
    )


def summarize(data, protocol, events, measured, counts):
    ref = protocol["reference"]
    paths = protocol["subsets"][-1]
    full = chosen(events, paths)
    if set(full) != measured:
        raise ValueError("full subset and live selections differ")
    opened = data["handshakes_us"]
    base = {e.identity for e in events if ref in e.copies}
    by_path = {}
    for i in paths:
        keys = {e.identity for e in events if i in e.copies}
        by_path[str(i)] = dict(
            unique=len(keys),
            reference_only=len(base - keys),
            path_only=len(keys - base),
            common=len(keys & base),
            open_us=opened[str(i)],
        )
    return dict(
        host=data["host"],
        version=data["version"],
        barrier_utc_us=data["barrier_utc_us"],
        elapsed_us=data["elapsed_us"],
        disconnects=data["disconnected"],
        counts=counts,
        by_path=by_path,
        events=len(events),
        all_paths=sum(len(e.copies) == len(paths) for e in events),
        by_symbol=dict(Counter(e.quote.name for e in events)),
        comparisons=[paired(events, ref, paths, sub) for sub in protocol["subsets"]],
    )


def sample(events, protocol, *, hotspot=None):
    groups = {name: [] for name in protocol["symbols"]}
    paths = protocol["subsets"][-1]
    length = LOAD["normal"]["length"]
    for e in events:
        rows = groups[e.quote.name]
        if len(e.copies) == len(paths) and (not rows or e.quote.update > rows[-1].quote.update):
            rows.append(e)
    if min(map(len, groups.values())) < -(-length // len(groups)):
        raise ValueError("insufficient common events for the declared load")
    if hotspot is not None:
        a, b, c = groups
        i, j = hotspot["sentinels"]
        leading = [a] * LOAD["burst"]["simultaneous"]
        leading[i], leading[j] = b, c
        names = list(groups)
        remaining = [names[i % len(names)] for i in range(LOAD["burst"]["subsequent_normal"])]
        series = {key: iter(values) for key, values in groups.items()}
        return [next(series[key]) for key in leading + remaining]
    return [e for row in zip(*groups.values()) for e in row][:length]


def load(path: Path):
    data = json.loads(gzip.decompress(path.read_bytes()))
    protocol = json.loads(PROTOCOL.read_bytes())
    events, measured, counts = read(data, protocol)
    return data, protocol, events, measured, counts


def prepare(path: Path, hotspot):
    """Derive both schedules and the public report from one validated capture."""
    data, protocol, events, measured, counts = load(path)
    rows = sample(events, protocol)
    public = dict(
        sha256=digest(path.read_bytes()),
        observed=summarize(data, protocol, events, measured, counts),
        tape=digest(wire([[e.identity, sorted(p.order for p in e.copies.values())] for e in rows])),
    )
    hot = sample(events, protocol, hotspot=hotspot)
    return public, rows, hot, data["handshakes_us"], protocol["replay"]
