from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path


def load_module():
    base = Path(__file__).resolve()
    candidates = []
    for parent in base.parents:
        candidates.append(parent / "scripts" / "check_i18n_core_parity.py")
        candidates.append(parent / "qmtl" / "scripts" / "check_i18n_core_parity.py")
    script = next((c for c in candidates if c.exists()), None)
    if script is None:
        raise FileNotFoundError("check_i18n_core_parity.py not found")

    spec = importlib.util.spec_from_file_location("check_i18n_core_parity", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _seed_docs(root: Path, ko_text: str, en_text: str) -> None:
    for filename in ("architecture.md", "time.md", "computation.md", "execution.md"):
        _write(root / "docs" / "ko" / "architecture" / filename, ko_text)
        _write(root / "docs" / "en" / "architecture" / filename, en_text)


def test_reports_missing_mirrored_file(tmp_path: Path) -> None:
    module = load_module()
    base = "# Title\n\n## Section\n\n### Subsection\n\nMUST\n"
    _seed_docs(tmp_path, base, base)
    (tmp_path / "docs" / "en" / "architecture" / "time.md").unlink()

    errors, warnings = module.check_i18n_core_parity(tmp_path)

    assert any("Missing mirrored file for architecture/time.md" in err for err in errors)
    assert warnings == []


def test_reports_heading_level_sequence_mismatch(tmp_path: Path) -> None:
    module = load_module()
    ko = "# Title\n\n## Section\n\n### Subsection\n\nMUST\n"
    en = "# Title\n\n## Section\n\n### Subsection\n\nMUST\n"
    _seed_docs(tmp_path, ko, en)
    _write(
        tmp_path / "docs" / "en" / "architecture" / "computation.md",
        "# Title\n\n## Section\n\n## Added\n\n## Added2\n\nMUST\n",
    )

    errors, warnings = module.check_i18n_core_parity(tmp_path)

    assert any(
        "Heading level sequence mismatch for architecture/computation.md" in err for err in errors
    )
    assert warnings == []


def test_normative_marker_count_delta_is_warning_not_error(tmp_path: Path) -> None:
    module = load_module()
    ko = (
        "# Title\n\n## Section\n\n### Subsection\n\n"
        "MUST SHOULD SHALL\n\n"
        "```text\nMUST SHALL\n# heading-like\n```\n\n"
        "`SHALL`\n"
    )
    en = (
        "# Title\n\n## Section\n\n### Subsection\n\n"
        "MUST SHOULD SHALL MUST SHALL SHOULD MUST MUST SHALL SHOULD MUST SHALL\n"
    )
    _seed_docs(tmp_path, ko, en)

    errors, warnings = module.check_i18n_core_parity(tmp_path)

    assert errors == []
    assert any("Normative marker count differs noticeably" in warning for warning in warnings)


def test_normative_marker_presence_mismatch_fails(tmp_path: Path) -> None:
    module = load_module()
    stable = "# Title\n\n## Section\n\n### Subsection\n\nMUST SHALL SHOULD MUST SHALL\n"
    _seed_docs(tmp_path, stable, stable)
    _write(
        tmp_path / "docs" / "ko" / "architecture" / "execution.md",
        "# Title\n\n## Section\n\n### Subsection\n\n",
    )
    _write(
        tmp_path / "docs" / "en" / "architecture" / "execution.md",
        "# Title\n\n## Section\n\n### Subsection\n\nMUST SHALL SHOULD MUST SHALL SHOULD\n",
    )

    errors, warnings = module.check_i18n_core_parity(tmp_path)

    assert any(
        "Normative marker presence mismatch for architecture/execution.md" in err for err in errors
    )
    assert warnings == []


def test_korean_normative_markers_are_counted(tmp_path: Path) -> None:
    module = load_module()
    stable = "# Title\n\n## Section\n\n### Subsection\n\nMUST SHALL SHOULD MUST SHALL\n"
    _seed_docs(tmp_path, stable, stable)
    _write(
        tmp_path / "docs" / "ko" / "architecture" / "time.md",
        (
            "# 제목\n\n## 섹션\n\n### 소절\n\n"
            "반드시 해야 한다.\n"
            "필수입니다.\n"
            "권고한다.\n"
            "권장합니다.\n"
            "하면 안 된다.\n"
        ),
    )
    _write(
        tmp_path / "docs" / "en" / "architecture" / "time.md",
        "# Title\n\n## Section\n\n### Subsection\n\n",
    )

    errors, warnings = module.check_i18n_core_parity(tmp_path)

    assert any(
        "Normative marker presence mismatch for architecture/time.md" in err for err in errors
    )
    assert warnings == []


def test_lowercase_obligation_counts_in_english_prose(tmp_path: Path) -> None:
    module = load_module()
    _seed_docs(tmp_path, "# 규칙\n" + "필수 " * 5, "# Rules\nA plan must meet every deadline.\n")
    errors, _ = module.check_i18n_core_parity(tmp_path)
    assert not errors


def test_spec_mapped_arch_doc_is_included_in_parity_targets(tmp_path: Path) -> None:
    module = load_module()
    base = "# Title\n\n## Section\n\n### Subsection\n\nMUST\n"
    _seed_docs(tmp_path, base, base)
    spec_file = tmp_path / "qmtl" / "foundation" / "spec.py"
    _write(
        spec_file,
        "ARCH_SPEC_VERSIONS = {'architecture': 'v1.0', 'new-contract': 'v1.0'}\n",
    )
    _write(
        tmp_path / "docs" / "ko" / "architecture" / "new-contract.md",
        base,
    )

    errors, warnings = module.check_i18n_core_parity(tmp_path)

    assert any("Missing mirrored file for architecture/new-contract.md" in err for err in errors)
    assert warnings == []


def test_main_returns_nonzero_with_actionable_output(
    tmp_path: Path, capsys
) -> None:
    module = load_module()

    rc = module.main(tmp_path)
    captured = capsys.readouterr().out

    assert rc == 1
    assert "i18n documentation parity check failed:" in captured
    assert "Suggested fixes:" in captured


def test_missing_versioned_page_in_both_languages_is_reported(tmp_path: Path) -> None:
    module = load_module()
    _seed_docs(tmp_path, "# 설계", "# Design")
    _write(
        tmp_path / "qmtl" / "foundation" / "spec.py",
        "ARCH_SPEC_VERSIONS = {'placement': 'v2.0-draft'}\n",
    )
    errors, _ = module.check_i18n_core_parity(tmp_path)
    assert len(errors) == 1
    assert "architecture/placement.md" in errors[0]


def test_discovers_missing_pages_in_either_locale(tmp_path: Path) -> None:
    module = load_module()
    _seed_docs(tmp_path, "# 설계", "# Design")
    _write(tmp_path / "docs/ko/index.md", "# 소개")
    _write(tmp_path / "docs/en/verification/cases/quotes.md", "# Quotes")
    errors, _ = module.check_i18n_core_parity(tmp_path)
    assert len(errors) == 2
    assert any("docs/en/index.md" in error for error in errors)
    assert any("docs/ko/verification/cases/quotes.md" in error for error in errors)


def test_compares_nested_heading_levels_and_relative_links(tmp_path: Path) -> None:
    module = load_module()
    _seed_docs(tmp_path, "# 설계", "# Design")
    _write(
        tmp_path / "docs/ko/verification/cases/sample.md",
        "# 사례\n## 검증\n### 시간\n[시간](../../architecture/time.md)\n",
    )
    _write(
        tmp_path / "docs/en/verification/cases/sample.md",
        "# Cases\n## Verification\n#### Timing\n[Plan](../../architecture/execution.md)\n",
    )
    errors, _ = module.check_i18n_core_parity(tmp_path)
    assert len(errors) == 2
    assert all("verification/cases/sample.md" in error for error in errors)
    assert any("mismatch at heading #3" in error for error in errors)
    assert any("time.md" in error and "execution.md" in error for error in errors)


def test_allows_translated_anchors_and_reordered_links_outside_examples(tmp_path: Path) -> None:
    module = load_module()
    _seed_docs(tmp_path, "# 설계", "# Design")
    _write(
        tmp_path / "docs/ko/contracts/author.md",
        "# 작성\n[시간](../architecture/time.md#시각)\n"
        "[실행](../architecture/execution.md)\n"
        "````md\n```\n### 예시\n[예시](unpublished.md)\n````\n",
    )
    _write(
        tmp_path / "docs/en/contracts/author.md",
        "# Authoring\n[Execution](../architecture/execution.md)\n"
        "[Time](../architecture/time.md#clock)\n[Again](../architecture/time.md)\n"
        "~~~markdown\n#### Example\n~~~\n`[draft](draft.md)`\n"
        "[External](https://example.org/demo.md)\n",
    )
    assert module.check_i18n_core_parity(tmp_path) == ([], [])


def test_uses_configured_primary_locale_with_english(tmp_path: Path) -> None:
    module = load_module()
    _write(
        tmp_path / "mkdocs.yml",
        "plugins:\n  - i18n:\n      languages:\n"
        "        - {locale: ja, default: true}\n        - {locale: en}\n",
    )
    for locale in ("en", "ja"):
        _write(tmp_path / "docs" / locale / "architecture/architecture.md", "# Design")
    _write(tmp_path / "docs/ja/verification/replay.md", "# Replay")
    errors, _ = module.check_i18n_core_parity(tmp_path)
    assert len(errors) == 1
    assert "docs/en/verification/replay.md" in errors[0]


def test_parity_script_runs_from_checkout_with_minimal_tree(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[2] / "scripts"
    (tmp_path / "scripts").mkdir()
    for script in ("check_i18n_core_parity.py", "check_docs_links.py"):
        shutil.copyfile(source / script, tmp_path / "scripts" / script)
    for locale in ("ko", "en"):
        _write(tmp_path / "docs" / locale / "architecture/architecture.md", "# Design")
    result = subprocess.run(
        [sys.executable, "scripts/check_i18n_core_parity.py"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "parity check passed" in result.stdout
