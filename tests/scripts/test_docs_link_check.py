from __future__ import annotations

import importlib.util
from pathlib import Path


def load_check() -> callable:
    base = Path(__file__).resolve()
    candidates = []
    for p in base.parents:
        candidates.append(p / "scripts" / "check_docs_links.py")
        candidates.append(p / "qmtl" / "scripts" / "check_docs_links.py")
    script = next((c for c in candidates if c.exists()), None)
    if script is None:
        raise FileNotFoundError("check_docs_links.py not found")
    spec = importlib.util.spec_from_file_location("check_docs_links", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module.check_docs_links


def test_detects_broken_relative_link(tmp_path: Path) -> None:
    check = load_check()
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("See [ref](reference/unknown.md)")
    errors = check(tmp_path, docs)
    assert any("Broken link" in e for e in errors)


def test_accepts_valid_relative_link(tmp_path: Path) -> None:
    check = load_check()
    docs = tmp_path / "docs"
    (docs / "reference").mkdir(parents=True)
    (docs / "reference" / "known.md").write_text("ok")
    (docs / "index.md").write_text("See [ref](reference/known.md)")
    errors = check(tmp_path, docs)
    assert errors == []


def test_flags_deprecated_tests_paths(tmp_path: Path) -> None:
    check = load_check()
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("See `tests/runtime/sdk/test_x.py`. Also tests/sdk/y.md")
    errors = check(tmp_path, docs)
    assert any("Deprecated tests path" in e for e in errors)


def test_allows_new_tests_qmtl_paths(tmp_path: Path) -> None:
    check = load_check()
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text("See `tests/qmtl/runtime/sdk/test_ok.py`.")
    errors = check(tmp_path, docs)
    assert errors == []


def test_checks_default_and_en_locales_but_skips_other_locales(tmp_path: Path) -> None:
    check = load_check()
    (tmp_path / "mkdocs.yml").write_text(
        """
plugins:
  - i18n:
      languages:
        - locale: ko
          default: true
        - locale: en
        - locale: ja
""".strip()
        + "\n",
        encoding="utf-8",
    )
    docs = tmp_path / "docs"
    (docs / "ko" / "architecture").mkdir(parents=True)
    (docs / "en" / "architecture").mkdir(parents=True)
    (docs / "ja" / "architecture").mkdir(parents=True)
    (docs / "ko" / "architecture" / "time.md").write_text("정상 링크", encoding="utf-8")
    (docs / "en" / "architecture" / "time.md").write_text(
        "See [broken](missing.md)",
        encoding="utf-8",
    )
    (docs / "ja" / "architecture" / "time.md").write_text(
        "See [broken](missing.md)",
        encoding="utf-8",
    )

    errors = check(tmp_path, docs)

    assert any("docs/en/architecture/time.md" in e for e in errors)
    assert not any("docs/ja/architecture/time.md" in e for e in errors)


def test_checks_nested_pages_in_both_locales(tmp_path: Path) -> None:
    check = load_check()
    docs = tmp_path / "docs"
    (tmp_path / "mkdocs.yml").write_text(
        "plugins:\n  - i18n:\n      languages:\n"
        "        - {locale: ko, default: true}\n        - {locale: en}\n",
        encoding="utf-8",
    )
    for locale in ("ko", "en"):
        directory = docs / locale / "verification" / "cases"
        directory.mkdir(parents=True)
        (directory / "quotes.md").write_text(
            "!!! note\n    [missing](../missing.md#quotes)\n",
            encoding="utf-8",
        )
    errors = check(tmp_path, docs)
    assert len(errors) == 2
    assert all("verification/cases/quotes.md" in error for error in errors)
    assert any("docs/en/" in error for error in errors)
    assert any("docs/ko/" in error for error in errors)


def test_ignores_code_and_checks_relative_reference_definitions(tmp_path: Path) -> None:
    check = load_check()
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.md").write_text(
        "```markdown\n[Missing](example.md)\n```\n"
        "`[Inline](inline.md)`\n[Link][ref]\n[ref]: absent.md\n"
        '[Available](index.md#section "page title")\n',
        encoding="utf-8",
    )
    errors = check(tmp_path, docs)
    assert len(errors) == 1
    assert "absent.md" in errors[0]
