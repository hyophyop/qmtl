"""Historical triage stays visible independently of issue and implementation state."""

import json
import sys
from collections import Counter
from pathlib import Path

import pytest

from scripts.design_audit import audit
from scripts.roadmap_status import design_coverage, lines, main, roadmap

ROOT = Path(__file__).resolve().parents[2]
BASIS = Path("verification/m46-design-audit/initial.json")
DOCS = tuple(Path("docs", lang, "verification/design_audit.md") for lang in ("ko", "en"))
CASES = json.loads((ROOT / "contracts/roadmap_audit.json").read_text())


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
    corrected = {k: r["required"] for k, r in findings.items() if r["initial"] != r["required"]}
    assert corrected == CASES["expected"]["correction"]
    assert sum(row["required"] == "verification" for row in findings.values()) == 20
    for rule, entry in findings.items():
        assert rule in status[entry["current"]]
        doc = ROOT / "docs/ko/verification" / entry["design"]
        assert f"Concept ID: `{rule}`" in doc.read_text()
    _, *rendered = lines({"design": status, "audit": findings})
    assert len(rendered) == sum(map(len, status.values()))
    assert sum("initial=" in line for line in rendered) == 42
    assert sum("required=implementation" in line for line in rendered) == 22


def test_milestone_guide_counts_rules_after_detailed_review(owners, status):
    findings = audit(ROOT, owners, status)
    counts = Counter((row["stage"], row["required"]) for row in findings.values())
    for doc in DOCS:
        rows = [line.split("|") for line in (ROOT / doc).read_text().splitlines() if line.startswith("| [M")]
        assert len(rows) == 10
        for number, (_, link, implementation, verification, _) in enumerate(rows, 47):
            stage = f"M{number}"
            assert link.strip().startswith(f"[{stage}](design_results.md#m{number}) ")
            assert int(implementation) == counts[stage, "implementation"]
            assert int(verification) == counts[stage, "verification"]


def test_cli_preserves_the_original_split_after_delivery(monkeypatch, capsys):
    options = ["roadmap_status", "--design-only", "--audit"]
    monkeypatch.setattr(sys, "argv", [*options, "--json"])
    main()
    data = json.loads(capsys.readouterr().out)
    assert data["audit_totals"] == {
        "initial": CASES["expected"]["initial"],
        "required": CASES["expected"]["required"],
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
    audit_copy(tmp_path)
    en = tmp_path / "docs/en/verification/design_audit.md"
    original = en.read_text()
    changed = original.replace(before, after, 1)
    assert changed != original
    en.write_text(changed)
    with pytest.raises(ValueError):
        audit(tmp_path, owners, status)


def audit_copy(target):
    for path in (BASIS, *DOCS):
        doc = target / path
        doc.parent.mkdir(parents=True, exist_ok=True)
        doc.write_bytes((ROOT / path).read_bytes())


def revised(text, locale, edit, value):
    focus = CASES["input"]["focus"]
    lines = text.splitlines(keepends=True)

    def row(concept):
        return next(i for i, s in enumerate(lines) if s.startswith(f"| [`{concept}`]"))

    i = row(focus)
    match edit:
        case "rule":
            lines[i] = lines[i].replace(focus, value)
        case "issue":
            lines[i] = lines[i].replace("2249", str(value))
        case "design":
            lines[i] = lines[i].replace("../architecture/design_principles.md", value)
        case "baseline":
            lines[i] = lines[i].replace("core/Qmtl/Observation.hs", value)
        case "swap_categories":
            j = row(value)
            v, impl = ("검증", "구현") if locale == "ko" else ("Verification", "Implementation")
            lines[i] = lines[i].replace(v + " [#", impl + " [#")
            lines[j] = lines[j].replace(impl + " [#", v + " [#")
        case "drop_correction":
            j = row(value)
            lines[j] = lines[j].replace("→구현" if locale == "ko" else "→Implementation", "")
        case "swap_rows":
            j = row(value)
            lines[i], lines[j] = lines[j], lines[i]
        case "reword":
            lines[i] = lines[i].rstrip("|\n") + f"({value}) |\n"
        case _:
            raise AssertionError(edit)
    return "".join(lines)


def change_both(target, edit, value):
    for path in DOCS:
        doc = target / path
        original = doc.read_text()
        changed = revised(original, path.parts[1], edit, value)
        assert changed != original
        doc.write_text(changed)


@pytest.mark.parametrize("name", tuple(CASES["input"]["paired_edits"]))
def test_same_edit_in_both_languages_is_checked_against_history(tmp_path, name, owners, status):
    audit_copy(tmp_path)
    original = audit(tmp_path, owners, status)
    change_both(tmp_path, *CASES["input"]["paired_edits"][name])
    if name in CASES["expected"]["readable"]:
        assert audit(tmp_path, owners, status) == original
    else:
        with pytest.raises(ValueError, match="M46"):
            audit(tmp_path, owners, status)
    # Restore both documents without needing Git history.
    audit_copy(tmp_path)
    assert audit(tmp_path, owners, status) == original


def test_status_after_delivery_is_not_a_frozen_assignment(tmp_path, owners, status):
    audit_copy(tmp_path)
    rule = CASES["input"]["focus"]
    past = audit(tmp_path, owners, status)
    changed = {k: [x for x in group if x != rule] for k, group in status.items()}
    changed["partial"].append(rule)
    now = audit(tmp_path, owners, changed)
    assert now == past | {rule: past[rule] | {"current": "partial"}}


def test_mismatch_stops_before_network_or_totals(tmp_path, monkeypatch, capsys, status):
    from scripts import roadmap_status as cli

    audit_copy(tmp_path)
    change_both(tmp_path, *CASES["input"]["paired_edits"]["other_issue"])
    stages = roadmap()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "roadmap", lambda: stages)
    monkeypatch.setattr(cli, "design_coverage", lambda: status)
    monkeypatch.setattr(cli, "fetch", lambda *_: pytest.fail("unexpected GitHub read"))
    monkeypatch.setattr(sys, "argv", ["roadmap_status", "--audit", "--json"])
    with pytest.raises(SystemExit) as problem:
        main()
    assert problem.value.code != 0
    out, err = capsys.readouterr()
    assert out == "" and CASES["input"]["focus"] in err and "issue" in err


@pytest.mark.parametrize("fault", ("source", "missing", "duplicate", "shape", "number", "unreadable"))
def test_incomplete_basis_cannot_certify_the_current_table(tmp_path, owners, status, fault):
    audit_copy(tmp_path)
    path = tmp_path / BASIS
    original = json.loads(path.read_bytes())
    rows = original["rows"]
    match fault:
        case "source":
            original["trace"] = original["classification"]
        case "missing":
            rows.pop()
        case "duplicate":
            rows[-1] = rows[0]
        case "shape":
            rows[0].pop()
        case "number":
            rows[0][3] = float(rows[0][3])
        case "unreadable":
            path.unlink()
    if path.exists():
        path.write_text(json.dumps(original))
    with pytest.raises(ValueError, match="M46"):
        audit(tmp_path, owners, status)


def test_stage_change_cannot_follow_the_same_incorrect_roadmap(tmp_path, owners, status):
    audit_copy(tmp_path)
    for path in DOCS:
        doc = tmp_path / path
        doc.write_text(doc.read_text().replace("## M47 ", "## M99 "))
    shifted = {issue: "M99" if label == "M47" else label for issue, label in owners.items()}
    with pytest.raises(ValueError, match="changed stage"):
        audit(tmp_path, shifted, status)
