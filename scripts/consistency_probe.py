"""Exercise a build's own Gateway, World and Events on controlled local inputs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from time import perf_counter_ns as clock

from qmtl_runtime import campaign_book, deployment
from qmtl_runtime.kernel import Kernel
from qmtl_runtime.transport import encode
from scripts.campaign_cases import query, review, submission
from scripts.dispatch_cases import case
from scripts.latency_io import kernel_path


def prepare(owner):
    call = owner.client().call
    dags, _ = case("data_dag")
    for op in ("publish", "analyze"):
        call(dict(op="submit", request_id=op, world="research", dag=dags[op]))
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        analysis = call(dict(op="lookup", request_id="analyze"))
        if analysis["progress"]["complete"]:
            break
        time.sleep(0.02)
    else:
        raise TimeoutError("application did not drain")
    for slot in ("A", "B"):
        receipt = call(submission(slot, slot))
        approval = review(
            receipt,
            "approve",
            "approve_" + slot,
            account="desk",
            maximum=2,
            expires=time.time_ns() + 900_000_000_000,
        )
        owner.operate("world", approval)
        owner.operate("world", review(call(query(receipt)), "activate", "activate_" + slot))
        if slot == "B":
            owner.operate("dag", dict(op="hold_stage", stage="first_record"))
        result = call(query(receipt, "resume"))
    owner.operate("world", review(result, "stop", "stop_B", scope="strategy"))
    owner.operate("dag", dict(op="hold_stage", stage=None))
    stopped = call(query(result, "resume"))
    late = review(stopped, "notice", "late_B", notice="F8")
    assert owner.operate("world", late)["notice_applied"]
    return {"analysis": analysis, "campaign": call(query(stopped))}


def volume(owner, path, answers):
    """Repeat the relevant private exchanges once, outside all timed calls."""
    progress = answers["analysis"]["progress"]
    request = dict(
        op="checkpoint", feed=progress["producer_run"], run=answers["analysis"]["receipt"]["run"]
    )
    account = answers["campaign"]["progress"]
    check = "valuation_source" in account["account"]
    checkpoint = []
    if check:
        response = owner._channel("events").call(request)
        assert response == {k: progress[k] for k in ("boundary", "ack")}
        checkpoint = [len(encode(request)), len(encode(dict(ok=True, value=response)))]
    producer = account["reuse"]["snapshot"]
    (comparison,) = account["reuse"]["comparisons"]
    reader = comparison["snapshot"]
    with Kernel(path) as kernel:
        if hasattr(campaign_book, "View"):
            calls = [kernel.exchange("campaignCompare", producer=producer, readers=[reader])]
            (pair,) = calls[0].value
        else:
            calls = [
                kernel.exchange("campaignShare", producer=producer, reader=reader, private=p)
                for p in (False, True)
            ]
            pair = dict(calculation=calls[0].value, strategy_state=calls[1].value)
        assert pair == {k: comparison[k] for k in pair} and not comparison["selected"]
    return dict(
        checkpoint=checkpoint,
        shares=[[c.request_bytes + 1, c.response_bytes] for c in calls],
        summary=account["account"]["summary"],
        position=producer["position"],
        applied=progress["contiguous"],
        ack=progress["ack"],
    )


def timed(owner, answers):
    batches = {}
    call = owner.client().call
    for name, original in answers.items():
        runs = [query(original, op) for op in ("lookup", "resume", "trace")]
        for kind, requests in (("single", runs * 4), ("burst", runs[:1] * 8)):
            observations = []
            for request in requests:
                start = clock()
                answer = call(request)
                observations.append((start, clock(), answer))
            block = []
            for request, (start, finish, answer) in zip(requests, observations, strict=True):
                current = answer["progress"]
                assert answer["receipt"] == original["receipt"] and current["complete"]
                key = "results" if name == "analysis" else "account"
                assert current[key] == original["progress"][key]
                if name == "campaign":
                    assert current["orders"] == original["progress"]["orders"]
                    assert not current["trade"] and not current["allowed"]
                block.append(
                    [
                        request["op"],
                        start,
                        finish,
                        len(encode(request)),
                        len(encode(dict(ok=True, value=answer))),
                    ]
                )
            batches[name + "_" + kind] = block
    return dict(load=os.getloadavg(), batches=batches)


def main():
    if (
        not __debug__
        or Path(deployment.__file__).resolve().parent != Path.cwd() / "python/qmtl_runtime"
    ):
        raise ValueError("a verified source tree with assertions is required")
    path = kernel_path()
    mode = input()
    with tempfile.TemporaryDirectory() as tmp:
        with deployment.Deployment(Path(tmp), path, mode=mode, diagnostics=True) as owner:
            answers = prepare(owner)
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
            wire = volume(owner, path, answers)
            timed(owner, answers)
            print(
                json.dumps(dict(revision=revision, artifact=owner.build, volume=wire)), flush=True
            )
            for message in sys.stdin:
                if message.strip() != "time":
                    raise ValueError("invalid measurement")
                print(json.dumps(timed(owner, answers)), flush=True)


if __name__ == "__main__":
    main()
