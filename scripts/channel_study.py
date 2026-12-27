"""Functional M13 comparison of synthetic exchange messages, with no network or clock."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from qmtl_runtime.channel_codec import Channel, Market, check
from qmtl_runtime.channel_compare import SourceBytes, predict_pairs, spot_pairs
from qmtl_runtime.channel_replay import (
    Access,
    Arrival,
    Feed,
    MarketStatus,
    Status,
    Trading,
    decisions,
    first_different,
    replay,
)
from qmtl_runtime.market_stream import Reason

FIXTURE = Path(__file__).resolve().parents[1] / "contracts" / "fixtures" / "network_channels.json"


def message(record):
    """The fixed example uses short decimal literals. Reconstruct them without binary floats."""
    if isinstance(record, dict):
        return "{" + ",".join(json.dumps(k) + ":" + message(v) for k, v in record.items()) + "}"
    if isinstance(record, list):
        return "[" + ",".join(map(message, record)) + "]"
    if isinstance(record, Decimal):
        return str(record)
    return json.dumps(record, allow_nan=False)


def _both(a, b, access, threshold):
    left, right = (decisions(trail, access(trail.feed), Decimal(threshold)) for trail in (a, b))
    signals, commands = {}, {}
    for trail, series in ((a, left), (b, right)):
        channel = trail.feed.channel
        signals[channel.value] = [step.signal for step in series]
        commands[channel.value] = [
            [step.observation.book.update if channel.spot else k, step.command.value]
            for k, step in enumerate(series, 1)
            if step.command is not None
        ]
    return dict(
        signals=signals,
        commands=commands,
        first_different_cut=first_different(left, right),
        every_event=False,
        substitute=False,
    )


def _inputs(feed, frames):
    source = SourceBytes.identify(feed, frames)
    return dict(
        count=source.count,
        bytes=source.size,
        sha256=source.digest,
        parse_ns=None,
        normalize_ns=None,
        copy_ns=None,
        copied_bytes=None,
    )


def binance(data):
    trails, costs, retired, duplicates = {}, {}, [], []
    for channel in (Channel.JSON, Channel.SBE):
        feed = Feed(channel, data["symbol"], data["session"], data["generation"], data["ttl_us"])
        packets, labels = [], []
        for name, update, generation, received, checked in data["owner_order"]:
            if channel.value != name:
                continue
            if channel is Channel.JSON:
                body = message(data["json"][str(update)]).encode()
            else:
                body = bytes.fromhex(data["sbe_hex"][str(update)])
            packets.append(Arrival(body, feed.session, generation, received, checked))
            labels.append(update)
        frames = tuple(packets)
        trail = replay(feed, frames)
        for selected in trail.selected:
            check(selected.book.update == labels[selected.position - 1])
        for item in trail.skipped:
            if item.reason == Reason.RETIRED.value:
                # The label belongs to the schedule. Retired payloads never enter the decoder.
                retired.append(labels[item.position - 1])
            if item.reason == Reason.DUPLICATE.value:
                duplicates.append(item.update)
        trails[channel.value] = trail
        costs[channel.value] = _inputs(feed, frames)
    a, b = trails.values()
    result = dict(
        **{key: [row.book.update for row in t.selected] for key, t in trails.items()},
        **spot_pairs(a, b),
        stale_generation=retired,
        duplicates=duplicates,
        last_expiry_us={key: t.selected[-1].expires_us for key, t in trails.items()},
        **_both(a, b, lambda feed: Access(feed, True, True), data["minimum_bid"]),
    )
    return result, costs


def _access(feed, market="REGISTERED", trading="OPEN", current=True, subscribed=True, grant=True):
    status = Status(
        feed.market,
        feed.session,
        feed.generation,
        MarketStatus(market),
        Trading(trading),
        0,
        100 if current else 1,
    )
    return Access(feed, subscribed, grant, status)


def predict(data):
    market = Market(data["market"], data["decimal_precision"])
    trails, costs = {}, {}
    for channel in (Channel.TOP, Channel.FULL):
        feed = Feed(channel, market, data["session"], data["generation"], 50)
        # These are synthetic owner cuts, not inferred venue timestamps.
        packets = tuple(
            Arrival(message(event).encode(), feed.session, feed.generation, k, k)
            for k, event in enumerate(data[channel.value], 1)
        )
        trails[channel] = replay(feed, packets)
        costs[channel.value] = _inputs(feed, packets)
    top, full = trails.values()
    ready = []
    for subscribed, current, state, trading, book, grant in data["readiness"]:
        access = _access(top.feed, state, trading, current, subscribed, grant)
        ready.append(access.reason(2, top.selected[-1] if book else None) is None)
    return dict(
        **predict_pairs(top, full),
        matching_ready=ready,
        **_both(top, full, _access, data["minimum_bid"]),
    ), costs


def study():
    data = json.loads(FIXTURE.read_text(), parse_float=Decimal)["input"]
    a, costs_a = binance(data["binance"])
    b, costs_b = predict(data["predict"])
    spot_blockers = []
    if a["only_json"] or a["only_sbe"]:
        spot_blockers.append("unpaired_updates")
    if a["conflict"]:
        spot_blockers.append("conflict")
    spot_blockers.append("unproven_continuity")
    return dict(
        result=dict(binance=a, predict=b),
        input_costs=costs_a | costs_b,
        field_evidence="unmeasured",
        blockers=dict(
            binance=spot_blockers,
            predict=["no_common_event_id", "missing_depth", "missing_source_time"],
        ),
    )


if __name__ == "__main__":
    print(json.dumps(study(), sort_keys=True, indent=2))
