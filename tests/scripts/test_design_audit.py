"""Historical triage stays visible independently of issue and implementation state."""

from pathlib import Path

import pytest

from scripts.design_audit import audit
from scripts.roadmap_status import design_coverage, lines, roadmap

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
    for rule, entry in findings.items():
        assert rule in status[entry["current"]]
        doc = ROOT / "docs/ko/verification" / entry["design"]
        assert f"Concept ID: `{rule}`" in doc.read_text()
    _, *rendered = lines({"design": status, "audit": findings})
    assert len(rendered) == sum(map(len, status.values()))
    assert sum("initial=" in line for line in rendered) == 42


@pytest.mark.parametrize(
    "before,after",
    [
        ("#2248", "#2249"),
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
