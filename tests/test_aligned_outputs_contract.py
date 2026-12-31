"""Check the alignment, previous-value, reservation and correction vectors without an SDK."""

import json
from pathlib import Path

CASE = json.loads(Path("contracts/fixtures/aligned_outputs.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]


def test_only_applied_inputs_may_advance_their_dependents():
    primary, peer = DATA["declaration"]["markets"]
    bars = {end: hi - lo for end, _, _, _, final, hi, lo, _ in DATA["history"] if final}
    positions, fills = {}, set()
    owned = DATA["config"]["inventory"]
    ready, joined, seen = False, False, False
    values, states, missing = [], [], []
    other = None
    for i, (kind, *args) in enumerate(DATA["events"], 1):
        if kind == "bar":
            end, _, _, _, final, hi, lo, _ = args
            if final:
                bars[end] = hi - lo
        elif kind == "fill":
            _, _, match, lots = args
            if match not in fills:
                owned += lots
                fills.add(match)
        elif kind == "quote":
            market, seq, time, at, bid, _ = args
            if seq == positions.get(market):
                continue
            positions[market] = seq
            if market == peer:
                other = time, bid
                continue
            assert market == primary
            cut = at - at % 60_000
            width = bars.get(cut, ["closed.minute", cut])
            aligned = other and other[0] == time
            gap = other[1] - bid if aligned else "alignment"
            probe = (other[1] if aligned else "alignment") if seen else -1
            values.append([i, gap, owned, seen, probe, width])
            if aligned:
                joined = gap >= 0
            if cut in bars:
                ready = width <= 7
            if not aligned:
                missing.append([i, "alignment", None])
            elif cut not in bars:
                missing.append([i, "closed.minute", cut])
            seen = bid >= 4
            states.append([i, len(states) + 1, ready, joined, seen])
    assert states == WANT["states"] and values == WANT["outputs"]
    assert missing == WANT["blocked"]
    n, gap, *_ = next(row for row in values if isinstance(row[1], int))
    assert WANT["compare"] == dict(
        row=n, left=["emit", ["ticks", gap]], right=["emit", ["ticks", -gap]],
        private=None, command=None,
    )


def test_only_ready_outputs_call_the_registered_division():
    name, version, shape, divisor = DATA["output_operation"]
    assert (name, version, shape) == ("desk.half_edge", 1, "floor_div")
    expected = WANT["output_operation"]
    assert expected["bindings"] == 1
    assert expected["calls"] == [
        [row, gap, gap // divisor] for row, gap, *_ in WANT["outputs"] if type(gap) is int
    ]


def test_cancel_request_preserves_quantity_and_duplicate_fill_is_inert():
    command = dict(WANT["commands"])
    reserved = 0
    matched = {}
    trace = []
    for i, (kind, *args) in enumerate(DATA["events"], 1):
        if i in command and command[i][1] == "new":
            reserved = command[i][-1]
        if kind == "fill":
            _, _, name, quantity = args
            if name not in matched:
                matched[name] = quantity
                reserved -= quantity
        if kind == "cancel_final":
            _, cancel, cumulative = args
            assert cancel == WANT["commands"][-1][1][0] and cumulative == sum(matched.values())
            reserved = 0
        assert reserved >= 0
        trace.append(reserved)
    assert trace == WANT["reserved"]
