"""Independent cases for simultaneous role replacement and unchanged market tapes."""

import json
from copy import deepcopy

from . import amount_state_cases as amount
from . import event_output_cases as events
from . import feature_sites_cases as features
from .event_cases import observations
from .strategy_cases import FIXTURES

CASE = json.loads((FIXTURES / "market_roles.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
ROLES = DATA["roles"]


def source(name):
    if name == "amount":
        return amount.declaration()
    if name in ("target", "pair"):
        return events.expected(name)
    if name in ("aligned", "names"):
        return deepcopy(DATA[name])
    return deepcopy(features.INPUT["examples"][name])


def recording(name, *, rename=False):
    tape = amount.tape() if name == "amount" else events.recording(name)
    if rename:
        names = dict(zip(source(name)["markets"], ROLES[name], strict=True))
        for event in tape["events"]:
            if "market" in event:
                event["market"] = names[event["market"]]
    return tape


def failures():
    return zip(DATA["invalid"], WANT["rejections"], strict=True)


def verify(name, rows, *, swap=False, original=False):
    before = amount.WANT if name == "amount" else events.WANT[name]
    if name == "amount":
        assert [row["private"] for row in rows] == [amount.state(s) for s in before["states"]]
    if swap:
        assert name == "pair"
        assert observations(rows) == WANT["swapped"]["rows"]
        first = next(
            n
            for n, (a, b) in enumerate(zip(before["edited"], observations(rows), strict=True), 1)
            if a != b
        )
        assert first == WANT["swapped"]["first_change"]
        expected = WANT["swapped"]["commands"]
    else:
        key = {"amount": "intent", "pair": "edited", "target": "with_quote"}[name]
        assert observations(rows) == before[key]
        expected = before["commands"] if original else WANT["commands"][name]
    commands = [[i, row["command"]] for i, row in enumerate(rows, 1) if row["command"]]
    assert commands == expected, (name, commands)
