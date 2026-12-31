"""Build the review tapes from independent market and strategy inputs."""

import json

from .market_cases import message, sample
from .strategy_cases import FIXTURES, recording


def bundle(*, lifecycle=False):
    spec = json.loads((FIXTURES / "recording_summary.json").read_bytes())
    data = spec["input"]
    pair = sample()["recording"]
    first, last = data["openings"]
    key, at, cumulative = data["release"]
    release = dict(type="cancel_final", at=[at] * 3, id=key, cumulative=cumulative)
    cancel = [message(first), message(last)]
    empty = [message(["X", 41, 0, 4, 6])]
    tapes = dict(
        draft=pair,
        closed=dict(pair, events=pair["events"][:data["prefix"]]),
        missing=dict(pair, events=empty),
        empty=recording(empty),
        cancel=recording(cancel),
        zero=recording([*cancel, release]),
        loss=recording([message(first), message(data["negative"]), release]),
    )
    if lifecycle:
        ledger = json.loads((FIXTURES / "world_lifecycle.json").read_bytes())
        data["edits"].update({
            f"obligations.{key}": edit for key, edit in ledger["input"]["obligation_cases"].items()
        })
        split = ledger["input"]["two_lots"]
        data["two_lots"] = split["quotes"]
        key, at = split["final"]
        assert split["notices"].keys() == ledger["expected"]["two_lots"].keys()
        spec["expected"]["two_lots"] = ledger["expected"]["two_lots"]
        for label, (lots, final) in split["notices"].items():
            events = [*cancel, message([*split["fill"], lots])]
            if final:
                events.append(dict(type="cancel_final", at=[at] * 3, id=key, cumulative=lots))
            tapes[label] = recording(events)
            spec["expected"]["cases"][label] = spec["expected"]["two_lots"][label]["recording"]
        extra = ledger["input"]["order_fills"]["both_orders"]
        tapes["both_orders"] = dict(pair, events=[*pair["events"], *map(message, extra)])
        want = ledger["expected"]["order_fills"]["both_orders"]
        spec["expected"]["both_orders"] = want
        spec["expected"]["cases"]["both_orders"] = want["recording"]
    return dict(spec, tapes=tapes)
