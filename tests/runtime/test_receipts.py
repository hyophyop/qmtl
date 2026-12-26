from copy import deepcopy

import pytest

from qmtl.session import _validated_run
from qmtl_runtime.transport import Failure

GOOD = {
    "receipt": {
        "accepted": True,
        "world": "research",
        "project": "p",
        "run": "r",
        "request_id": "q",
        "action": "analyze",
    },
    "grant": {
        "world": "research",
        "action": "lookup",
        "domain": "research_data",
        "trade": False,
        "read": True,
        "version": 1,
    },
    "progress": {"complete": True, "state": "complete"},
}


@pytest.mark.parametrize(
    "group,key,bad",
    [
        ("receipt", "world", "other"),
        ("receipt", "project", "other"),
        ("receipt", "run", "other"),
        ("receipt", "accepted", 1),
        ("grant", "action", "publish"),
        ("grant", "domain", "other"),
        ("grant", "trade", True),
        ("grant", "read", False),
        ("grant", "version", True),
        ("progress", "state", "gap"),
        ("progress", "complete", False),
    ],
)
def test_receipt_bound_to_read_and_request(group, key, bad):
    ref = {"op": "lookup", "run": "r"}
    assert _validated_run(GOOD, ref, "p") == GOOD
    wrong = deepcopy(GOOD)
    wrong[group][key] = bad
    with pytest.raises(Failure, match="invalid_response"):
        _validated_run(wrong, ref, "p")
