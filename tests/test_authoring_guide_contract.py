"""Review the guide expectations without either SDK or a running world."""

import json
import re
from pathlib import Path

FIXTURES = Path("contracts/fixtures")
SPEC = json.loads((FIXTURES / "authoring_guide.json").read_bytes())
DATA, WANT = SPEC["input"], SPEC["expected"]


def test_first_evaluation_is_the_only_submission():
    first = json.loads((FIXTURES / f"{DATA['source']}.json").read_bytes())["expected"]["first"]
    assert first["data"].split("@")[0] == DATA["data"]
    assert first["action"] == "evaluate" and first["live"] is False
    assert WANT["first"]["first_valid"] == [DATA["quotes"][0], first["seq"], 1]
    assert first["intent"] == "empty"
    assert (
        WANT["first"]["valid_decisions"]
        == first["decisions"]
        == first["rows"] - first["duplicates"]
    )
    assert WANT["first"]["hypothetical"] == first["commands"] == 0
    assert WANT["effects"] == dict(receipts=1, jobs=1, rows=first["rows"], commands=0)


def test_edits_preserve_original_roles_and_fallbacks():
    plans = WANT["plans"]
    _, threshold, size = DATA["target"]
    limit, capped = DATA["cap"]
    closes = DATA["closing_ticks"]
    before = [size if close >= threshold else 0 for close in closes]
    assert WANT["target_lots"] == before
    assert WANT["capped_lots"] == [
        capped if close >= limit else old for close, old in zip(closes, before, strict=True)
    ]
    markets = DATA["cross"][:2]
    assert plans["cross"][1] == plans["revised"][1] == markets
    assert plans["swapped"][1] == markets[::-1] == DATA["roles"]
    assert WANT["ttl_ms"]["cross"] == DATA["cross"][-1]
    assert WANT["ttl_ms"]["revised"] == WANT["ttl_ms"]["swapped"] == DATA["alternative"][-1]
    assert plans["prices"] == plans["changed"]
    assert plans["changed"][2] == sorted(WANT["state"])
    assert plans["armed"][2] == ["armed", *plans["confirmed"][2]]
    assert [v[0] for v in WANT["operations"].values()] == [
        *DATA["local_operations"],
        DATA["register"],
    ]
    assert len(plans) == 15


def test_both_guides_use_the_same_ordered_blocks_and_show_setup():
    def blocks(lang):
        text = Path("docs", lang, "contracts/strategy_authoring.md").read_text()
        assert all(word in text for word in ("folder", "world.registry()", "world.register(watch)"))
        return re.findall(r"^```(python|rust)\n([\s\S]*?)\n```$", text, re.M)

    examples = blocks("ko")
    assert examples == blocks("en")
    for _, first in examples[:2]:
        assert "result = " in first and "json" not in first.lower()
    assert [language for language, _ in examples] == ["python", "rust"] * 11
