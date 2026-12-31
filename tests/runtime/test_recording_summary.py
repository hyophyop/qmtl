"""Compare the same handle with original, historical and inconsistent observations."""

from copy import deepcopy

import pytest
from qmtl import Failure
from qmtl.session import _validated_run
from qmtl.world import _run
from qmtl_runtime.transport import encode

from scripts.installed_recording_summary import capture, earlier, edits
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
