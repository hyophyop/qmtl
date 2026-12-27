"""Structural controls. Wall-clock suitability is decided from the explicit host runs."""

from dataclasses import replace
import subprocess
import json

import pytest

from scripts.latency_check import compare
from scripts.latency_inputs import actions, b1, burst, control, normal, quotes_at
from scripts.latency_io import invoke, records
from scripts.strategy_cases import DEFINITIONS


def test_async_exception_does_not_poison_ring(kernel_path):
    result = subprocess.check_output(
        [kernel_path, "--probe", "check-ring", "+RTS", "-T", "-N2"], timeout=15
    )
    assert json.loads(result) == {"wraps": 1024}


@pytest.mark.parametrize(
    "tape",
    [
        normal(20),
        quotes_at("offset", [173013000, 173013000, 173014000]),
        b1(),
        control(),
        burst(),
        actions(5),
        quotes_at("reject", [0] * 20, capacity=0),
    ],
)
def test_issued_id_and_complete_writes(kernel_path, tape):
    for mode, layout in [("direct", "one"), ("queue", "II"), ("ring", "LL")]:
        spec = tape.spec(DEFINITIONS, mode=mode, layout=layout, speed=10000, force=mode == "queue")
        raw = invoke(kernel_path, spec, local_socket=mode != "direct")
        assert compare(tape, spec, raw) is None
        if raw.commands:
            fault = compare(tape, spec, replace(raw, commands=raw.commands[:-1]))
            assert fault.rule == "CAP-EXECUTION-ADAPTERS" and fault.input == max(tape.required)
    with pytest.raises(ValueError, match="incomplete"):
        records(b'{"uncompleted"')


def test_unhandled_gap_and_broken_clock_are_refused(kernel_path):
    spec = normal(3).spec(DEFINITIONS, speed=10000)
    for changes, reason in [
        ({"events": [spec["events"][0], *spec["events"][2:]], "schedule_ns": [0, 0]}, "gap"),
        ({"schedule_ns": [2, 1, 3]}, "invalid_schedule"),
    ]:
        with pytest.raises(ValueError, match=reason):
            invoke(kernel_path, {**spec, **changes})


@pytest.mark.parametrize("name", ["normal", "burst", "control", "delayed"])
def test_market_pair_loss_and_first_divergence(kernel_path, name):
    from scripts.market_cases import WANT, load_tape

    tape = load_tape(name)
    spec = tape.spec(DEFINITIONS, mode="queue", speed=10000, force=True)
    raw = invoke(kernel_path, spec, local_socket=True)
    assert compare(tape, spec, raw) is None
    total, held, new, amend, x, y = WANT["load"][name]
    assert len(raw.samples) == total and len(raw.commands) == new + amend
    assert sum(bool(p["frames"][0].get("blocked")) for p in raw.proof) == held
    assert raw.footer["runtime"]["positions"] == [["X", x], ["Y", y]]
    if raw.commands:
        fault = compare(tape, spec, replace(raw, commands=raw.commands[1:]))
        assert fault.rule == "CAP-EXECUTION-ADAPTERS" and fault.input == min(tape.required)
    fault = compare(tape, spec, replace(raw, commands=raw.commands + ({"extra": True},)))
    assert fault.rule == "EXEC-RESERVATION" and fault.input == total
    fault = compare(tape, spec, replace(raw, proof=raw.proof[:1] + raw.proof))
    assert fault.rule == "TIME-OBSERVATION" and fault.input == 1
    first, second, *rest = raw.proof
    row = dict(second["frames"][0], reserved=2)
    changed = (first, {**second, "frames": [row]}, *rest)
    fault = compare(tape, spec, replace(raw, proof=changed))
    assert fault.rule == "DEC-QUOTE-INTENT" and fault.input == 1
