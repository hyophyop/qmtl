"""Independent, synthetic checks of the path proposal. No transport or runtime."""

import json
from pathlib import Path

import pytest

CASES = Path(__file__).resolve().parents[1] / "contracts" / "fixtures"
SPEC = json.loads((CASES / "network_paths.json").read_text(encoding="utf-8"))
INPUT, EXPECTED = SPEC["input"], SPEC["expected"]


def test_replay_pins_the_chosen_copy_across_generation_changes() -> None:
    trial, expected = INPUT["receive"], EXPECTED["receive"]
    assert trial["base"] == "market_data.json#input.race"
    race = json.loads((CASES / "market_data.json").read_text(encoding="utf-8"))["input"]["race"]
    assert race["session"] == expected["session"]
    original = race["copies_in_owner_order"]
    later = trial["next_copies_in_owner_order"]
    current = [row for row in later if row[1] == trial["active_generations"][str(row[0])]]
    assert len(later) - len(current) == expected["retired_copies"]

    # A single synthetic source session. Apply the generation fence only to new arrivals.
    eligible = original + current
    sequences = range(race["last_applied"] + 1, max(row[2] for row in eligible) + 1)
    selected = []
    for seq in sequences:
        copies = [row for row in eligible if row[2] == seq]
        assert len({(row[3], row[4]) for row in copies}) == 1
        path, generation, _, _, _, received, _ = copies[0]
        selected.append([seq, path, generation, received + race["ttl_us"]])
    assert min(original, key=lambda row: row[5])[0] != selected[0][1]
    assert selected == expected["selected_seq_path_generation_expiry_us"]
    fresh = [seq for seq, _, _, expiry in selected if trial["replay_at_us"] < expiry]
    assert fresh == expected["fresh_on_replay"]
    assert {
        reader: [seq for seq in fresh if reader not in trial["revoked"] and seq > cursor]
        for reader, cursor in trial["readers_last_applied"].items()
    } == expected["deliver_after_restart"]


def test_preparation_does_not_authorize_a_send() -> None:
    trial, expected = INPUT["send"], EXPECTED["send"]
    first_ready = next(path for path, status in trial["preparation"] if status == "ready")
    assert [
        first_ready
        if check["generation_current"] and not check["revoked"] and check["now_us"] < trial["expires_us"]
        else None
        for check in trial["final_checks"]
    ] == expected["commit_paths"]


@pytest.mark.parametrize("interruption,written", INPUT["send"]["lost_after_consumption"].items())
def test_unproven_outcome_retains_the_obligation(interruption: str, written: int) -> None:
    trial, expected = INPUT["send"], EXPECTED["send"]
    assert 0 <= written <= trial["request_bytes"]
    stage = {0: "before_first_byte", trial["request_bytes"]: "response_lost"}
    assert stage.get(written, "partial_write") == interruption

    # The fault injector knows the byte count. Recovery sees only the durable grant record.
    restart, consumed = trial["on_restart"], trial["durable_consumption"]
    assert consumed["path"] == expected["commit_paths"][-1] != restart["available_path"]
    assert consumed["command"] == trial["command"]
    assert consumed["attempt"] == expected["consumptions"] == 1
    assert not restart["outcome_proven"]
    assert expected["reissues"] == 0
    assert expected["held_while_unknown"] == trial["reservation_units"]


def test_late_fill_after_timeout_belongs_to_the_command() -> None:
    trial, expected = INPUT["send"], EXPECTED["send"]
    # There was only one occupied slot, even with two terminal callbacks.
    assert trial["terminations"] == ["timeout", "late_body_complete"]
    assert expected["returned_slots"] == min(1, len(trial["terminations"]))
    copies = trial["late_fills"]
    assert {path for path, *_ in copies} == {expected["commit_paths"][-1], trial["on_restart"]["available_path"]}
    assert {cmd for _, cmd, _, _ in copies} == {trial["command"]}
    fills = {(cmd, fill, units) for _, cmd, fill, units in copies}
    assert len(fills) == len({(cmd, fill) for cmd, fill, _ in fills})
    filled = sum(units for _, _, units in fills)
    assert filled == expected["unique_filled_units"]
    assert trial["reservation_units"] - filled == expected["remaining_units"]


def test_overlap_counts_shared_paths_once_and_preserves_headroom() -> None:
    trial, expected = INPUT["overlap"], EXPECTED["overlap"]
    occupied = set().union(*trial["shared_active"], trial["opening"], trial["closing"])
    assert len(occupied) == expected["occupied"]
    required = len(occupied | {trial["candidate"]}) + trial["reserved_slots"]
    assert [
        required <= limit and age <= trial["max_age_ms"] and current
        for limit, age, current in trial["cases"]
    ] == expected["can_prepare"]


def test_observer_cost_is_charged_once_and_cannot_buy_a_deadline_miss() -> None:
    trial, expected = INPUT["cost"], EXPECTED["cost"]
    windows = list(zip(trial["off"], trial["observe"], trial["apply"], strict=True))
    assert [observe - off for off, observe, _ in windows] == expected["observation_overhead"]
    savings = [off - applied for off, _, applied in windows]
    assert savings == expected["savings_after_overhead"]
    gains, decisions = [], []
    for switch_cost, misses, fresh, applied in trial["cases"]:
        if not fresh or misses > trial["allowed_misses"]:
            gains.append(None)
            decisions.append("rollback" if applied else "reject")
        else:
            gain = trial["horizon"] * min(savings) - switch_cost - trial["margin"]
            gains.append(gain)
            decisions.append("switch" if gain > 0 else "keep")
    assert gains == expected["gain_if_eligible"]
    assert decisions == expected["decision"]


def test_faster_than_observation_only_can_still_be_more_expensive_than_off() -> None:
    trial, expected = INPUT["cost"], EXPECTED["cost"]["expensive"]
    windows = list(zip(trial["off"], trial["observe"], trial["expensive_apply"], strict=True))
    gross = [observe - applied for _, observe, applied in windows]
    net = [off - applied for off, _, applied in windows]
    assert gross == expected["saving_vs_observe"]
    assert net == expected["saving_vs_off"]
    assert min(gross) > 0 > max(net)
    assert expected["decision"] == "keep"
