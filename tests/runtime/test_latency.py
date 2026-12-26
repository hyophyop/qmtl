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
