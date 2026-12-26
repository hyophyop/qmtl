"""The service and SDK must observe readiness before the deadline."""

from __future__ import annotations

import os
import socket
from types import SimpleNamespace

import pytest

from qmtl import session
from qmtl_runtime import deployment
from qmtl_runtime.startup import Observation, Refusal, Startup
from qmtl_runtime.transport import Failure
from scripts.dispatch_cases import case

INPUT, EXPECTED = case("startup")
MS = 1_000_000


def test_startup_decisions_use_one_monotonic_deadline():
    decisions = []
    origin = 491_904_200
    for stage, elapsed, status, cancelled in INPUT["observations"]:
        window = Startup.started(stage, origin)
        assert window.deadline_ns == origin + INPUT["limits_ms"][stage] * MS
        decision = window.decide(origin + elapsed * MS, Observation(status), cancelled=cancelled)
        decisions.append(decision.value)
        if isinstance(decision, Refusal):
            with pytest.raises(Failure) as error:
                window.remaining(origin + elapsed * MS, Observation(status), cancelled=cancelled)
            assert error.value.stage == stage
            assert error.value.code == decision.value and error.value.remedy
    assert decisions == EXPECTED["decisions"]


def clock(*values):
    ticks = iter(n * MS for n in values)
    return SimpleNamespace(monotonic_ns=lambda: next(ticks))


@pytest.mark.parametrize(
    "end,want", tuple(zip(INPUT["reply_ms"], EXPECTED["after_reply"], strict=True))
)
def test_readiness_uses_time_after_the_probe(tmp_path, kernel_path, monkeypatch, end, want):
    owner = deployment.Deployment(tmp_path, kernel_path, mode="pseudo-distributed")
    child = SimpleNamespace(poll=lambda: None)
    monkeypatch.setattr(deployment, "time", clock(0, INPUT["first_probe_ms"], end))
    monkeypatch.setattr(deployment.Quest, "prepare", lambda _: None)
    if want == "ready":
        owner._wait_until_ready("questdb", child)
    else:
        with pytest.raises(Failure, match=f"questdb / {want}"):
            owner._wait_until_ready("questdb", child)


@pytest.mark.parametrize(
    "data,expected",
    [
        (b"{", "startup_timeout"),
        (b'{"ok":true,"value":{}}\n', "startup_timeout"),
        (b'{"ok":false}\n', "invalid_response"),
    ],
)
def test_launch_pipe_is_bounded_even_after_the_first_byte(monkeypatch, data, expected):
    limit = INPUT["limits_ms"]["launcher"]
    last = limit if expected == "startup_timeout" else limit - 1
    monkeypatch.setattr(session, "time", clock(0, limit - 1, last))
    read, write = os.pipe()
    with os.fdopen(read, "rb") as stream, os.fdopen(write, "wb") as writer:
        writer.write(data)
        writer.flush()
        with pytest.raises(Failure, match=f"launcher / {expected}"):
            session._owner_response(stream)


def test_early_launch_reply_and_owner_error():
    assert session._owner_profile(b'{"ok":true,"value":{"id":1}}\n') == {"id": 1}
    with pytest.raises(Failure, match="questdb / startup_exited"):
        session._owner_profile(b'{"ok":false,"error":"startup_exited","stage":"questdb"}\n')


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_occupied_port_and_early_exit_return_the_lease_and_keep_its_identity(
    tmp_path, kernel_path, monkeypatch, mode
):
    owner = deployment.Deployment(tmp_path, kernel_path, mode=mode)
    addr = owner.addresses["questdb"]
    with socket.socket() as external:
        external.bind((addr.host, addr.port))
        external.listen()
        with pytest.raises(Failure, match="questdb / address_in_use"), owner:
            pytest.fail("used an occupied port")
        with socket.create_connection((addr.host, addr.port), timeout=1):
            pass
        assert owner.owned == ()
    identity = (tmp_path / "identity.json").read_bytes()
    monkeypatch.setenv("QMTL_JAVA", "/usr/bin/false")
    with pytest.raises(Failure, match="questdb / startup_exited"), owner:
        pytest.fail("opened with a dead dependency")
    assert not owner.owned and (tmp_path / "identity.json").read_bytes() == identity
    assert not (tmp_path / "gateway/state.sqlite").exists()
