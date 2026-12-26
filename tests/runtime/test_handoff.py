"""Real journal, QuestDB, consumer checkpoints and process restart."""

import json
from pathlib import Path
import time

import pytest
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.transport import Failure
from qmtl_runtime.evidence import reconcile, point

TRIAL = json.loads(Path("contracts/fixtures/storage_handoff.json").read_bytes())
INPUT = TRIAL["input"]
EXPECTED = TRIAL["expected"]


def submit(peer, name, dag):
    return peer.call({"op": "submit", "request_id": name, "world": "research", "dag": dag})


def trace(peer, name):
    return peer.call({"op": "trace", "request_id": name})["progress"]["trace"]


def complete(peer, name):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        t = trace(peer, name)
        if t["complete_evidence"]:
            return t
        time.sleep(0.04)
    raise AssertionError((t["timestamps"], t["contiguous"], t["ack"]))


def test_transfer(tmp_path, kernel_path, examples):
    dag, sample = examples
    with Deployment(tmp_path, kernel_path, mode="pseudo-distributed", diagnostics=True) as owner:
        peer = owner.client()
        feed = submit(peer, "publish", dag["input"]["publish"])["receipt"]["run"]
        for i, (op, *args) in enumerate(INPUT["writes"]):
            if op == "restart":
                owner.stop("events", crash=True)
                owner.start("events")
                result = "restarted"
            else:
                request = {"op": op, "feed": feed, "generation": args[0]}
                if op == "append":
                    request.update(n=args[1], offset=args[2])
                with pytest.raises(Failure, match="unauthorized"):
                    peer.call(request)
                try:
                    result = owner.operate("events", request)["decision"]
                except Failure as error:
                    result = error.code
            t = trace(peer, "publish")
            assert (result, t["generation"], t["published"]) == tuple(
                EXPECTED[key][i] for key in ("actions", "generations", "published")
            ), i
        assert [event["row"] for event in t["events"]] == sample["input"]["quotes"][:14]
        assert [event["generation"] for event in t["events"]] == [1] * 13 + [3]
        assert [h["reason"] for h in t["handoffs"]] == ["transfer", "restart"]
        assert not t["complete_evidence"]


@pytest.mark.parametrize("mode", ["pseudo-distributed", "distributed"])
def test_application_survives_interrupted_ack(tmp_path, kernel_path, examples, mode):
    dag, sample = examples
    before = INPUT["recover"]
    with Deployment(tmp_path, kernel_path, mode=mode, diagnostics=True) as owner:
        peer = owner.client()
        owner.operate("events", {"op": "interrupt", "fault": {"delay": 12}})
        submit(peer, "publish", dag["input"]["publish"])
        pub = trace(peer, "publish")
        assert pub["request"]["artifact"] == pub["current_artifact"]
        assert (
            pub["request"]["accepted_ns"]
            <= pub["request"]["durable_ns"]
            <= pub["events"][0]["accepted_ns"]
        )
        delayed = EXPECTED["delayed"]
        assert pub["timestamps"]["query_ns"] == delayed["stored_count"]
        assert pub["events"][11]["query_ns"] is None and pub["events"][12]["query_ns"]
        assert pub["contiguous"] == delayed["contiguous"]
        owner.operate("events", {"op": "interrupt", "fault": {}})
        owner.operate("dag", {"op": "pause_ack", "paused": True})
        deadline = time.monotonic() + 6
        while trace(peer, "publish")["contiguous"] != 13:
            assert time.monotonic() < deadline
        start = submit(peer, "analyze", dag["input"]["analyze"])
        assert start["progress"]["state"] == "pending_ack"
        snapshot = trace(peer, "analyze")
        assert snapshot["applied"] == before["stop_after_application_before_ack"]
        assert snapshot["ack"] == before["last_ack"]
        assert not snapshot["complete_evidence"]
        owner.stop("dag", crash=True)
        owner.start("dag")
        restored = complete(peer, "analyze")
        assert restored["applied"] == restored["ack"] == EXPECTED["recovered"]["ack"]
        assert [r["applied_ns"] for r in snapshot["events"][:13]] == [
            r["applied_ns"] for r in restored["events"][:13]
        ]
        assert [r["row"] for r in restored["events"]] == sample["input"]["quotes"]
        assert [r["effect"][1] for r in restored["events"]] == sample["expected"]["spread_ticks"]
        for event in restored["events"]:
            for a, b in EXPECTED["causal_edges"]:
                assert event[a] <= event[b]
        owner.operate("world", {"op": "permission", "subject": "researcher", "read": False})
        with pytest.raises(Failure, match="read_revoked"):
            trace(peer, "analyze")
    with Deployment(tmp_path, kernel_path, mode=mode) as replacement:
        fresh = replacement.client()
        with pytest.raises(Failure, match="read_revoked"):
            trace(fresh, "analyze")
        replacement.operate("world", {"op": "permission", "subject": "researcher", "read": True})
        again = complete(fresh, "analyze")
        assert again["events"] == restored["events"]
        assert again["generation"] == restored["generation"] + 1
        assert fresh.call({"op": "resume", "request_id": "analyze"})["receipt"] == start["receipt"]


def test_no_false_confirmation():
    with pytest.raises(Failure, match="invalid_checkpoint"):
        reconcile({"events": [], "binding": {"ack": 1}}, [], [], [])
    row = {"accepted_ns": 4, "durable_ns": 3, "query_ns": None, "ack_ns": None, "row": [1, 0, 3, 4]}
    assert point(row, None, None)["clock_reversal"] == [["accepted_ns", "durable_ns"]]
    with pytest.raises(Failure, match="conflict"):
        point(row, {"input": [1, 0, 4, 5]}, None)
