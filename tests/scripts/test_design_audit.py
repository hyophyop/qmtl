"""Historical triage stays visible independently of issue and implementation state."""

import json
import sys
from pathlib import Path

import pytest

from scripts.design_audit import audit
from scripts.roadmap_status import design_coverage, lines, main, roadmap

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def owners():
    return {number: stage.label for stage in roadmap() for number in stage.issues}


@pytest.fixture(scope="module")
def status():
    return design_coverage()


def test_m46_audit_and_current_status_are_independent(owners, status):
    findings = audit(ROOT, owners, status)
    assert len(findings) == 42
    assert {r["issue"] for r in findings.values()} == set(range(2248, 2269))
    assert findings["DEC-DIRECTION"]["initial"] == "verification"
    assert findings["DEC-POSITION-TARGET"]["initial"] == "implementation"
    corrected = [rule for rule, row in findings.items() if row["initial"] != row["required"]]
    assert corrected == ["CAP-EXECUTION-ADAPTERS"]
    assert findings[corrected[0]]["required"] == "implementation"
    assert sum(row["required"] == "verification" for row in findings.values()) == 20
    for rule, entry in findings.items():
        assert rule in status[entry["current"]]
        doc = ROOT / "docs/ko/verification" / entry["design"]
        assert f"Concept ID: `{rule}`" in doc.read_text()
    _, *rendered = lines({"design": status, "audit": findings})
    assert len(rendered) == sum(map(len, status.values()))
    assert sum("initial=" in line for line in rendered) == 42
    assert sum("required=implementation" in line for line in rendered) == 22


def test_cli_preserves_the_original_split_after_delivery(monkeypatch, capsys):
    options = ["roadmap_status", "--design-only", "--audit"]
    monkeypatch.setattr(sys, "argv", [*options, "--json"])
    main()
    data = json.loads(capsys.readouterr().out)
    assert data["audit_totals"] == {
        "initial": {"implementation": 21, "verification": 21},
        "required": {"implementation": 22, "verification": 20},
        "current": {"implemented": 42},
    }
    assert data["audit"]["CAP-EXECUTION-ADAPTERS"]["required"] == "implementation"
    monkeypatch.setattr(sys, "argv", options)
    main()
    assert capsys.readouterr().out.splitlines()[1:4] == [
        "M46 initial implementation=21 verification=21",
        "M46 required implementation=22 verification=20",
        "M46 current implemented=42",
    ]


@pytest.mark.parametrize(
    "before,after",
    [
        ("#2248", "#2249"),
        ("Verification→Implementation", "Verification"),
        ("M47 ·", "M48 ·"),
        ("SEM-DELAYED-STREAM", "DEC-DIRECTION"),
        ("Implementation [#2248]", "Verification [#2248]"),
        ("SEM-DELAYED-STREAM", "MASKED"),
    ],
)
def test_a_missing_or_misassigned_rule_cannot_vanish(tmp_path, before, after, owners, status):
    for locale in ("ko", "en"):
        path = Path("docs", locale, "verification/design_audit.md")
        text = (ROOT / path).read_text()
        (tmp_path / path).parent.mkdir(parents=True)
        (tmp_path / path).write_text(text.replace(before, after, 1) if locale == "en" else text)
    with pytest.raises(ValueError):
        audit(tmp_path, owners, status)
