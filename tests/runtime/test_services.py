"""Same real owners and independent expectations on both single-host deployments."""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import socket
import time

import pytest

from scripts.receipt_checks import counts
from scripts.response_checks import DATA, WANT
from qmtl_runtime.config import COMPONENTS, MODES, Settings
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import Address, Failure, decode, encode


def await_result(channel, request, until, *, timeout=8):
    start = time.monotonic()
    while True:
        last = channel.call({"op": "lookup", "request_id": request})["progress"]
        if until(last):
            return last
        if time.monotonic() - start > timeout:
            pytest.fail(f"{request} stalled at {last}")
        time.sleep(0.03)


def assert_output(result, fixture):
    expect = fixture["expected"]
    assert result["inputs"] == fixture["input"]["quotes"]
    assert result["applied"] == expect["applied"]
    assert [r[1] for r in result["results"]] == expect["spread_ticks"]
    assert [r[2] for r in result["results"]] == expect["mean_numerators"]
    assert result["mean_denominator"] == expect["mean_denominator"]
    assert result["warmup"] == [1, 2]
    assert result["ack"] == result["contiguous"] == len(expect["applied"])
    assert result["complete"] and result["first_result"]


def submit_interrupted(channel, body, *, short_request=False):
    """Cut the request before dispatch or disconnect after sending it."""
    wire = encode(body)
    announced = len(wire) + (DATA["missing"] if short_request else 0)
    with closing(channel.address.connect(5)) as conn:
        conn.request(
            "POST",
            "/v1",
            body=wire,
            headers={
                "Authorization": "Bearer " + channel.token,
                "X-Qmtl-Project": channel.project,
                "Content-Type": "application/json",
                "Content-Length": str(announced),
            },
        )
        if short_request:
            conn.sock.shutdown(socket.SHUT_WR)
            with conn.getresponse() as reply:
                assert reply.status == 422
                assert WANT["short_request"].items() <= decode(reply.read()).items()


def submit(channel, dags, name, req=None):
    return channel.call(
        {"op": "submit", "world": "research", "dag": dags[name], "request_id": req or name}
    )


def test_kernel_types_and_capabilities(kernel_path, examples):
    contract, sample = examples
    inputs = contract["input"]
    expected = contract["expected"]
    with Kernel(kernel_path) as kernel:
        plan = kernel("plan", dag=inputs["analyze"])
        for ports, want, same in zip(
            inputs["ports"], expected["ports"], expected["same_graph"], strict=True
        ):
            dag = deepcopy(inputs["analyze"])
            dag["output"]["spread"]["ports"] = ports
            if same is None:
                with pytest.raises(Failure, match=want):
                    kernel("plan", dag=dag)
                continue
            assert (kernel("plan", dag=dag) == plan) is same
            quote = inputs["example_quote"]
            result = kernel(
                "observe",
                source_key=["demo", "X", 1, "s"],
                history=[],
                live=[[1, 0, quote["bid"], quote["ask"]]],
                resume=False,
                dag=dag,
            )
            assert result["results"][0][1] == want
        for deps, pub, analyze in zip(
            inputs["dependencies"], expected["append"], expected["analyze"], strict=True
        ):
            ready = kernel("ready", services=True, **deps)
            assert (ready["publish"], ready["analyze"]) == (pub, analyze)
        for field, value, reason in (("ir", 2, "unsupported_ir"), ("aliases", {}, "unknown_field")):
            with pytest.raises(Failure, match=reason):
                kernel("plan", dag={**inputs["analyze"], field: value})
        for bad, reason in [
            ({"type": "float"}, "invalid_type"),
            ({"op": "market@2"}, "unsupported_operation"),
        ]:
            dag = deepcopy(inputs["publish"])
            dag["source"].update(bad)
            with pytest.raises(Failure, match=reason):
                kernel("plan", dag=dag)
        assert kernel("sample", source_key=["demo", "X", 1, "s"]) == sample["input"]["quotes"]


@pytest.mark.parametrize("mode", MODES)
def test_deployment(tmp_path, kernel_path, examples, mode):
    contract, sample = examples
    dags = contract["input"]
    expectation = contract["expected"]
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as deploy:
        assert deploy.owned == COMPONENTS
        channel = deploy.client()
        for role in ("world", "events", "dag", "gateway"):
            cap = deploy._channel(role).call(
                {"op": "ready", **({"subject": "researcher"} if role == "dag" else {})}
            )
            assert cap["service"] == role
        with pytest.raises(Failure, match="configuration_mismatch"):
            replace(deploy._channel("events"), artifact="f" * 64).call(
                {"op": "publish", "feed": "mixed", "owner": "researcher"}
            )
        capabilities = channel.call({"op": "ready"})
        assert capabilities["mode"] == mode
        assert capabilities["world"] == dags["world"]
        assert capabilities["domain"] == "research_data"
        for role in COMPONENTS:
            cap = capabilities["capabilities"][role]
            assert cap["owner"] == ("project" if mode == MODES[0] else "operator")
            assert cap["reachable"] and not cap["host_loss"]
        for denied in ("order", "promote"):
            with pytest.raises(Failure, match=expectation["research_" + denied]):
                channel.call({"op": denied, "world": "research"})
        with pytest.raises(Failure, match="unauthorized"):
            replace(channel, project="stranger").call({"op": "ready"})
        with pytest.raises(Failure, match="unauthorized"):
            channel.call({"op": "interrupt", "fault": {}})
        # The very same publish must be accepted exactly once after a short request.
        request = dict(op="submit", world="research", dag=dags["publish"], request_id="publish")
        submit_interrupted(channel, request, short_request=True)
        assert set(counts(deploy.data).values()) == {0}
        with pytest.raises(Failure, match="not_found"):
            channel.call({"op": "lookup", "request_id": "publish"})
        deploy.operate("events", {"op": "interrupt", "fault": {"delay": 12}})
        first = submit(channel, dags, "publish")
        assert first["receipt"]["accepted"]
        assert set(counts(deploy.data).values()) == {1}
        assert first["receipt"]["plan"] == {"kind": "publish", "ir": 1, "tags": ["demo", "quote"]}
        assert first["progress"]["sample"] == sample["input"]["quotes"][:3]
        assert first["progress"]["published"] == first["progress"]["max_seen"] == 13
        assert first["progress"]["contiguous"] == 11 and first["progress"]["missing"] == 12
        ready = channel.call({"op": "ready"})
        assert (
            ready["actions"]["publish"] == "ready" and ready["actions"]["analyze"] == "waiting_history"
        )
        retry = deepcopy(dags)
        retry["publish"]["output"]["tags"].reverse()
        assert submit(channel, retry, "publish")["receipt"] == first["receipt"]
        with pytest.raises(Failure, match="request_conflict"):
            submit(channel, dags, "analyze", "publish")
        submit_interrupted(
            channel,
            {"op": "submit", "world": "research", "dag": dags["analyze"], "request_id": "analyze"},
        )
        original = channel.call({"op": "lookup", "request_id": "analyze"})
        assert original["progress"]["binding"]["stream"] == first["progress"]["stream"]
        deploy.stop("gateway", crash=True)
        deploy.start("gateway")
        second = submit(channel, dags, "analyze")
        assert second["receipt"] == original["receipt"]
        assert second["progress"]["state"] == "waiting_history"
        assert second["progress"]["binding"]["stream"] == first["progress"]["stream"]
        deploy.operate("events", {"op": "interrupt", "fault": {}})
        result = await_result(channel, "analyze", lambda row: row["complete"])
        assert_output(result, sample)
        assert result["duplicates"] == sample["expected"]["duplicates"]
        assert result["history"] == sample["input"]["history"]
        assert result["live"] == sample["input"]["live"]
        assert result["producer_run"] == first["receipt"]["run"]
        assert channel.call({"op": "lookup", "run": second["receipt"]["run"]})["progress"] == result
        assert len(deploy.operate("events", {"op": "inspect"})["bindings"]) == 1
        deploy.stop("events")
        assert channel.call({"op": "health"})["alive"]
        ready = channel.call({"op": "ready"})
        assert ready["actions"]["publish"] == "events_unavailable"
        assert ready["actions"]["lookup"] == "ready"
        with pytest.raises(Failure, match="events_unavailable"):
            submit(channel, dags, "publish", "offline")
        assert channel.call({"op": "lookup", "request_id": "analyze"})["progress"] == result
        deploy.start("events")
        if mode == MODES[0]:
            deploy.stop("questdb")
            assert channel.call({"op": "health"})["alive"]
            assert channel.call({"op": "ready"})["actions"]["publish"] == "storage_unavailable"
            with pytest.raises(Failure, match="storage_unavailable"):
                submit(channel, dags, "publish", "offline")
            deploy.start("questdb")
        assert channel.call({"op": "ready"})["actions"]["publish"] == "ready"
        deploy.stop("world")
        down = channel.call({"op": "ready"})
        assert down["actions"]["analyze"] == "services_unavailable"
        assert (
            down["capabilities"]["dag"]["reachable"] and not down["capabilities"]["world"]["reachable"]
        )
        deploy.start("world")
        assert (
            channel.call({"op": "lookup", "run": first["receipt"]["run"]})["receipt"]
            == first["receipt"]
        )
        with pytest.raises(Failure, match="project_busy"):
            with Deployment(tmp_path, kernel_path, mode=mode):
                pytest.fail("second owner acquired")
        for secret in (channel.token, deploy.project.operator):
            assert secret not in repr(channel)
            assert all(secret not in p.read_text() for p in tmp_path.rglob("*.log"))
    assert deploy.owned == ()
    for addr in deploy.addresses.values():
        with socket.socket() as sock:
            assert sock.connect_ex((addr.host, addr.port)) != 0


def test_no_fallback_and_checked_sources():
    with pytest.raises(Failure):
        Settings.parse({"role": "gateway"})
    for endpoint in ("", "http://bad.example:1234", "https://me:secret@host:123", "http://127.0.0.1"):
        with pytest.raises(Failure, match="invalid_configuration"):
            Address.parse(endpoint)
    for raw in [b'{"op":"one","op":"two"}', b'{"body":{"bid":5,"bid":6}}', b"NaN", b"0.05"]:
        with pytest.raises(Failure, match="invalid_input"):
            decode(raw)


def test_startup_rollback(tmp_path, kernel_path):
    # A failed DAG Manager cannot own the preceding services indefinitely.
    (tmp_path / "dag").write_text("unrelated file")
    owner = Deployment(tmp_path, kernel_path, mode=MODES[0])
    with pytest.raises(Failure, match="dag / startup_exited") as failed:
        with owner:
            pytest.fail("blocked path accepted")
    assert owner.owned == ()
    assert (tmp_path / "dag").read_text() == "unrelated file"
    assert (tmp_path / "identity.json").exists()
    assert "token" not in str(failed.value)
    for addr in owner.addresses.values():
        with socket.socket() as sock:
            assert sock.connect_ex((addr.host, addr.port)) != 0
