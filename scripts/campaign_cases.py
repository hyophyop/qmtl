"""Scenario inputs shared by the applied service and installation checks."""

from copy import deepcopy
from .dispatch_cases import case
from .strategy_cases import DEFINITIONS, main_case

DATA, WANT = case("campaign")


def body(slot="A", *, placement="local", past=False, incident=False):
    recording = main_case()
    history = recording["history"]
    index = next(i for i, c in enumerate(history) if c["at"][0] == DATA["backfill_ms"])
    backfill = [history.pop(index)]
    if past:
        recording["events"] = [
            event for event in recording["events"] if event["at"][2] <= DATA["actors"][2][-1]
        ]
    if incident:
        last = next(e for e in reversed(recording["events"]) if e["type"] == "quote")
        # The reader has the quote, but its executor applies it 51 ms later.
        # The expiry is still anchored to the recorded receive time.
        last["at"][2] = last["at"][1] + DATA["incident"]["delay_ms"]
    return dict(
        kind="campaign",
        strategy=deepcopy(DEFINITIONS[DATA["definition"]]),
        recording=recording,
        backfill=backfill,
        slot=slot,
        account=DATA["account"],
        placement=placement,
        execution="replay" if past else "paper",
        artifact="current",
        policy=DATA["policy"],
        latency="exploratory",
        load=dict(
            feed="recorded",
            market="X",
            sharing="account",
            rules=1,
            interval_ms=50,
            burst=1,
            failure="process",
            budget_us=None,
        ),
    )


def submission(request_id, slot="A", **changes):
    return dict(op="submit", world="paper", request_id=request_id, dag=body(slot, **changes))


def sample(**changes):
    data = body(**changes)
    return {k: data[k] for k in ("strategy", "recording", "backfill")}


def review(result, action, key, **parameters):
    progress = result["progress"]
    return dict(
        op="review",
        action=action,
        id=key,
        proof=progress["proof"],
        run=result["receipt"]["run"],
        revision=progress["decision"]["revision"],
        **parameters,
    )


def query(result, operation="lookup"):
    return dict(op=operation, run=result["receipt"]["run"])


def validate(result):
    progress = result["progress"]
    binding = progress["binding"]
    assert set(binding) == set(DATA["binding"])
    assert binding["graph"] == result["receipt"]["graph"]
    assert binding["run"] == result["receipt"]["run"]
    assert not result["grant"]["trade"] and not progress["trade"]
    return progress
