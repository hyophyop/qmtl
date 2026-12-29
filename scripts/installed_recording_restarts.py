"""Read a single campaign across service changes, authority checks and withdrawal."""

import json
from pathlib import Path

from installed_recording_summary import check_recording, earlier, edit, instruct
from installed_run_progress import read_batches
from qmtl import Cross, Recording, campaign


def observe_restarts(owner, world, spec):
    """Only the operator of the temporary deployment can advance this campaign."""
    handle = world.submit(
        Cross("X", "Y", 2, 1, 100), data=Recording(spec["tapes"]["draft"]),
        action=campaign("restart", "main"), request_id="restart_main",
    )
    channel = owner.client()
    lookup = dict(op="lookup", run=handle.run)
    history = []

    def observe(state, label="first"):
        body = channel.call(lookup)
        assert body["receipt"] == handle.receipt and body["grant"]["trade"] is False
        status = body["progress"]
        assert status["state"] == state and status["trade"] is False
        check_recording(body["summary"], spec, label)
        history.append(body)
        return status

    observe("candidate", "draft")
    instruct(owner, handle, "approve")
    observe("approved", "draft")
    instruct(owner, handle, "activate")
    observe("committed", "active")

    def first_order():
        owner.operate("dag", dict(op="hold_stage", stage="first_record"))
        handle.resume()
        status = observe("reconciled")
        assert status["allowed"] and len(status["orders"]) == 1
        return status["posted"]

    try:
        posted = first_order()
        for role in ("dag", "world"):
            owner.stop(role, crash=True)
            owner.start(role)
            for verified in (False, True):
                if verified:
                    handle.resume()
                held = observe("recheck_required")
                assert not held["allowed"] and held["verified"] is verified
                assert held["posted"] == posted
            instruct(owner, handle, "recheck", suffix=role)
            rechecked = observe("committed")
            assert not rechecked["allowed"] and rechecked["posted"] == posted
            resumed = first_order()
            assert resumed == posted
        instruct(owner, handle, "stop", scope="strategy")
        stopping = observe("withdrawn")
        assert not stopping["complete"] and stopping["posted"] == posted
    finally:
        owner.operate("dag", dict(op="hold_stage", stage=None))
    handle.resume()
    stopped = observe("withdrawn")
    assert stopped["complete"] and stopped["posted"] == posted
    assert handle.summary() == history[0]["summary"]
    return str(handle.reference()), history


def check_restarts(folder, rust, owner, world):
    spec = json.loads(Path(__file__).with_name("recording_summary.json").read_bytes())
    reference, history = observe_restarts(owner, world, spec)
    first, last = history[0], history[-1]
    health = dict(op="health")
    script = [(health, dict(ok=True, value=owner.client().call(health)), 0)]
    expected = []

    def add(body, *, valid=True):
        run = body["receipt"]["run"]
        script.append((dict(op="lookup", run=run), dict(ok=True, value=body), 0))
        status = body["progress"]
        seen = [run, status["state"], status["stage"], status["complete"]]
        expected.append(seen if valid else "invalid_response")

    add(first)
    script.append(script[-1])  # Reopen once more to establish the handle for all waits.
    for body in history:
        add(body)
        add(earlier(body))
        add(earlier(body, omit=True))
        add(edit(body, "summary.recording.recorded_fills", [1]), valid=False)
    add(edit(last, "summary.recording.confirmed_slot_net", [0]), valid=False)
    add(last)
    batches = [[reference, 4 * len(history)]]
    for report, details in read_batches(folder, rust, batches, script):
        assert report == expected
        print(json.dumps(dict(
            stage="recording_restarts", observations=len(history), outcomes=len(report),
            refusals=report.count("invalid_response"), **details,
        )), flush=True)
