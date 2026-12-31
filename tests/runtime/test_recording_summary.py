"""Compare the same handle with original, historical and inconsistent observations."""

from copy import deepcopy

import pytest
from qmtl import Cross, Failure, Recording, campaign
from qmtl.session import _validated_run
from qmtl.world import _run
from qmtl_runtime.transport import encode

from examples.python.review_form import instruction
from scripts.installed_recording_summary import capture, earlier, edits, instruct
from scripts.lifecycle_cases import SCENARIO, WANT
from scripts.market_cases import message, sample
from scripts.recording_summary_cases import bundle


def test_campaign_status_is_readable_after_every_rejected_reply(world):
    owner, paper = world
    spec = bundle(lifecycle=True)
    _, captured = capture(owner, paper, spec)
    seen = set()
    for label, (reference, original) in captured.items():
        stable = deepcopy(original)
        current = _run(paper, original)
        assert str(current.reference()) == reference

        def read(view):
            request = dict(op="lookup", run=current.run)
            checked = _validated_run(view, request, original["receipt"]["project"])
            return _run(paper, checked, expected=current._accepted).summary()

        for omit in (True, False):
            old = earlier(original, omit=omit)
            assert encode(read(old)) == encode(old["summary"])
        for (version, name), bad in edits(spec, label, original):
            with pytest.raises(Failure, match=spec["expected"]["invalid"]):
                read(bad)
            if version == "current":
                seen.add(name)
        assert encode(original) == encode(stable)
        assert read(original) == current.summary() == stable["summary"]
        # A fresh read uses the current account, which can have changed since capture.
        assert paper.reopen(reference).run == current.run
    assert seen == set(spec["input"]["edits"])


def test_stopped_notices_require_the_original_order_when_names_overlap(world):
    owner, paper = world
    data = SCENARIO["order_fills"]
    want = WANT["order_fills"]
    change = data["before_second"]
    tape = sample()["recording"]
    tape["events"][3] = message(change["replace"])
    tape["events"].extend(map(message, change["append"]))
    run = paper.submit(
        Cross("X", "Y", 2, 1, 100), data=Recording(tape),
        action=campaign("paired", "late"), request_id="before_second",
    )
    instruct(owner, run, "approve")
    instruct(owner, run, "activate")
    owner.operate("dag", dict(op="hold_stage", stage="first_record"))
    try:
        run.resume()
        instruct(owner, run, "stop", scope="strategy")
    finally:
        owner.operate("dag", dict(op="hold_stage", stage=None))
    run.resume()
    lookup = dict(op="lookup", run=run.run)
    stopped = owner.client().call(lookup)
    assert len(stopped["progress"]["orders"]) == 1
    for i, ((notice, target), result) in enumerate(zip(data["notices"], want["notices"], strict=True)):
        args = dict(notice=notice)
        if target is not None:
            args["target"] = target
        request = instruction(stopped, f"late_{i}", "notice", args)
        if isinstance(result, str):
            with pytest.raises(Failure, match=result):
                owner.operate("world", request)
            assert owner.client().call(lookup) == stopped
        else:
            reply = owner.operate("world", request)
            assert reply["notice_applied"] is result and reply["trade"] is False
            assert owner.operate("world", request) == reply
    owner.stop("world", crash=True)
    owner.start("world")
    assert owner.operate("world", request) == reply
    status = owner.client().call(lookup)["progress"]
    assert status["lifecycle"]["obligations"] == want["after_stop"]
    assert not status["allowed"] and not status["trade"]
    assert status["orders"] == stopped["progress"]["orders"]
    assert status["posted"][-1][1:] == ["fill", "F8", "O8", 1]
    assert paper.reopen(str(run.reference())).run == run.run
