"""Independent reference format and service selection, without either SDK."""

import hashlib
import json
import re
from pathlib import Path

FIXTURES = Path("contracts/fixtures")
SPEC = json.loads((FIXTURES / "run_reference.json").read_bytes())
DATA, EXPECTED = SPEC["input"], SPEC["expected"]


def test_nested_receipt_has_a_portable_representation():
    receipt = DATA["encoding_example"]
    body = json.dumps(receipt, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert (
        body
        == '{"accepted":true,"plan":{"kind":"simulate","labels":["호가",null,false,-17]},"project":"p1","request_id":"q7","run":"R7","world":"paper"}'
    )
    check = hashlib.sha256(body.encode("utf-8")).hexdigest()
    assert f"paper@1:{receipt['run']}:{check}" == EXPECTED["text"]
    assert len(f"paper@1:{'b' * 32}:{check}") == 105


def test_only_a_complete_reference_can_reach_lookup():
    pattern = re.compile("paper@1:[A-Za-z0-9][A-Za-z0-9_-]{0,79}:[a-f0-9]{64}")
    sample = EXPECTED["text"]
    assert pattern.fullmatch(sample)
    value = sample.rsplit(":", 1)[-1]
    for malformed in DATA["malformed"]:
        token = malformed.format(
            sum=value, upper=value.upper(), nonhex="z" + value[1:], long="a" * 81
        )
        assert not pattern.fullmatch(token)
    assert EXPECTED["malformed"] == ["invalid_input", 0]


def test_current_grant_and_matching_acceptance_are_both_required():
    wanted = json.loads((FIXTURES / "accepted_run.json").read_bytes())["input"]["handle"]
    assert EXPECTED["text"].split(":")[1] == wanted
    assert EXPECTED["read"] == {"op": "lookup", "run": wanted}

    def observe(access, run, receipt):
        if access == "revoked":
            return "read_revoked"
        if run != wanted:
            return "not_found"
        if receipt != "same":
            return "recovery_required"
        return run

    assert {k: observe(*v) for k, v in DATA["cases"].items()} == EXPECTED["cases"]
    assert EXPECTED["effects"]["fresh_reads"] == sum(EXPECTED["effects"].values()) == 1
