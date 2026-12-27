"""Independent old-state calculation over the established finalized-bar timeline."""

import json
from pathlib import Path

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "state_edit.json").read_bytes())
DATA, WANT = CASE["input"], CASE["expected"]
BASE = json.loads((ROOT / DATA["base"]).read_bytes())
TAPE, OBSERVED = BASE["input"], BASE["expected"]


def inputs():
    # Reuse independent close evidence, never the implementation's decisions.
    for event, window, intent in zip(
        TAPE["events"], OBSERVED["outcomes"], OBSERVED["intent"], strict=True
    ):
        if window and window[0] == "ready":
            yield event[1], window[4], None
        else:
            assert intent in {"duplicate", "unconfirmed", "unavailable", "no_trigger"}
            yield None, None, intent
    for seq, at in DATA["more"]:
        last = OBSERVED["outcomes"][-1]
        assert last[0] == "ready" and 0 <= at - last[1] <= TAPE["max_age_ms"]
        yield seq, last[4], None


def evaluate(*, replace, gate):
    previous, armed, version = TAPE["slot"][1], DATA["new_slot"][1], 0
    rows = []
    for seq, width, skip in inputs():
        if skip:
            decision = skip
        else:
            ok = width <= TAPE["threshold"]
            ask = DATA["narrow_ask"] if seq in DATA["narrow"] else DATA["ask"]
            spread_ok = ask - TAPE["buy"][0] >= DATA["min_spread"]
            decision = "bid" if previous and ok and (not gate or armed) else "empty"
            previous, armed = ok and (not replace or spread_ok), previous and ok
            version += 1
        rows.append((decision, previous, armed, version))
    return tuple(map(list, zip(*rows, strict=True)))


def commands(intents):
    serial = DATA["first_order"]
    order = f"O{serial}"
    first = intents.index("bid")
    # The cancellation remains pending throughout. Further bids cannot open a rival.
    cancel = intents.index("empty", first + 1)
    return [
        [first + 1, [order, "new", TAPE["market"], *TAPE["buy"]]],
        [cancel + 1, [f"C{serial + 1}", "cancel", order]],
    ]


def test_only_previous_values_are_visible_during_the_transition():
    assert TAPE["slot"][0] == DATA["name"] != DATA["new_slot"][0]
    for variant, change, gate in [
        ("add_only", False, False),
        ("replace_only", True, False),
        ("edited", True, True),
    ]:
        decisions, prior, armed, versions = evaluate(replace=change, gate=gate)
        assert decisions == WANT["original" if variant == "add_only" else variant]
        paired = zip(decisions, WANT["original"], strict=True)
        first = next((i for i, (a, b) in enumerate(paired, 1) if a != b), None)
        assert first == WANT["first_change"][variant]
        assert versions == WANT["version"]
        if change:
            assert (prior, armed) == (WANT["previous"], WANT["armed"])
        assert commands(decisions) == WANT["commands" if gate else "original_commands"]


def test_changes_keep_existing_inputs_and_distinguish_update_and_output_scope():
    assert WANT["ports"] == [TAPE["market"] + "." + p for p in ("ask", "bid", "minute")]
    errors = {effect: (reason, site) for effect, reason, site in WANT["invalid"]}
    assert len(errors) == len(WANT["invalid"])
    assert errors["add_twice"] == ("conflicting_write", DATA["name"])
    assert errors["replace_missing"] == errors["read_missing"] == errors["unowned"]
    assert errors["other_output"] == errors["write_other"] == ("unauthorized_effect", "sell")
    for kind in ("close", "partial", "handler"):
        assert errors[kind + "_output"] == ("invalid_port", "buy")
        assert errors[kind + "_update"] == ("invalid_port", "updates")
