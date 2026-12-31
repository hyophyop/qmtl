"""Reopen pending and finished output receipts through fresh installed readers."""

import json
from pathlib import Path

from installed_run_reference import Readers
from installed_wait_deadline import peer
from qmtl import Quotes, Recording, evaluate, read_strategy, simulate
from qmtl.references import fingerprint
from qmtl_runtime.transport import encode


def with_declaration(reply, strategy):
    # Keep the graph consistent so only the declaration can fail the pending read.
    receipt = reply["receipt"]
    plan = dict(receipt["plan"], strategy=strategy)
    return dict(reply, receipt=dict(receipt, plan=plan, graph=fingerprint(strategy)))


def check_output_receipts(folder, rust, owner, world):
    fixture = json.loads(Path(__file__).with_name("output_receipts.json").read_bytes())
    data, expected = fixture["input"], fixture["expected"]["receipt"]
    channel = owner.client()
    requests = []
    script = []

    def respond(request, reply):
        script.append((request, dict(ok=True, value=reply), 0))

    respond({"op": "health"}, channel.call({"op": "health"}))
    plan = read_strategy(encode(data["declaration"]))
    actions = {"evaluate": evaluate, "simulate": simulate}
    rejected = 0
    for name in data["receipt_cases"]["actions"]:
        owner.operate("gateway", dict(op="hold_stage", stage="accepted"))
        try:
            action = actions[name]
            current = world.submit(plan, data=Recording(fixture["tape"]), action=action)
            legacy = world.submit(Quotes("X", 5, 12, 2, 1), data="day1@7", action=action)
        finally:
            owner.operate("gateway", dict(op="hold_stage", stage=None))

        for stage in data["receipt_cases"]["stages"]:
            if stage == "reconciled":
                current, legacy = current.resume().wait(), legacy.resume().wait()
            for handle, kind in ((legacy, "omitted"), (current, "declared")):
                lookup = dict(op="lookup", request_id=handle.request_id)
                original = channel.call(lookup)
                assert original["progress"]["stage"] == stage
                assert bool(original["progress"].get("rows")) == (stage == "reconciled")
                assert expected[kind] == "read"
                ok = [str(handle.reference()), stage]
                read = {"lookup": handle.request_id}
                respond(lookup, original)
                requests.append((read, ok))
                if kind == "omitted":
                    continue
                for strategy in fixture["invalid"]:
                    respond(lookup, with_declaration(original, strategy))
                    requests.append((read, expected["invalid"]))
                    rejected += 1
                respond(lookup, original)
                requests.append((read, ok))

    path = folder / "observed-output.json"
    with peer(path, script * 4):
        Readers(path, rust, fixture).verify(requests)
    print(json.dumps(dict(stage="output_receipts", paths=4, refused=rejected,
                          read=len(requests)-rejected, trade=False)), flush=True)
