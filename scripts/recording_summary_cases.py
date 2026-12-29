"""Build the review tapes from independent market and strategy inputs."""

import json

from .market_cases import message, sample
from .strategy_cases import FIXTURES, recording


def bundle():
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
    return dict(spec, tapes=tapes)
