"""Derive the result from the original request and independently supplied catalog."""

import json
from pathlib import Path


def fixture(name):
    return json.loads(Path("contracts/fixtures", name + ".json").read_bytes())


AUTHOR = fixture("strategy_authoring")["input"]
SPEC = fixture("request_recovery")
SOURCE, WANT = SPEC["input"], SPEC["expected"]


def resolve(edit):
    plan = AUTHOR["defaults"] | AUTHOR["base"] | SOURCE["local"] | edit
    plan["data"] = SOURCE["aliases"].get(plan["data"], plan["data"])
    return plan


def test_each_conflict_changes_one_component():
    assert AUTHOR["recovery"]["id"] == SOURCE["request"]
    assert resolve({}) == AUTHOR["defaults"] | AUTHOR["base"]
    for variant, edit in SOURCE["other"].items():
        differences = {key for key, value in resolve(edit).items() if resolve({})[key] != value}
        assert differences == {"same": set(), "plan": {"window"}}.get(variant, {variant})


def test_read_before_resolution():
    def result(server, local):
        if server == "revoked":
            return "read_revoked"
        if server == "absent":
            return "not_found"
        if local in ("damaged", "unsafe_permissions"):
            return "recovery_required"
        received = resolve(SOURCE["other"][server])
        if local not in ("absent", "other_scope_damaged") and received != resolve({}):
            return "request_conflict"
        return received["data"]

    assert {case: result(*params) for case, params in SOURCE["cases"].items()} == WANT["cases"]


def test_read_only():
    assert WANT["calls"] == {
        "current": ["lookup"],
        "previous": ["lookup", "references"],
        "invalid": ["lookup"],
        "denied": ["lookup"],
    }
    assert WANT["invalid_scope"] == "invalid_response"
    for key in ("reference_changes", "submissions", "resumes", "withdrawals", "live_grants"):
        assert WANT[key] == 0

