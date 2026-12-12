from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import unquote

import yaml

_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_INLINE_CODE_RE = re.compile(r"(`+).+?\1")
_LINK_RE = re.compile(
    r"(?:!?\[[^\]]*\]\(|^\s*\[[^\]]+\]:)\s*(?:<([^>]+)>|([^\s)]+))"
)
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


def _find_i18n_config(plugins: object) -> dict[str, object] | None:
    if not isinstance(plugins, list):
        return None
    for plugin in plugins:
        if not (isinstance(plugin, dict) and "i18n" in plugin):
            continue
        i18n_cfg = plugin.get("i18n")
        if isinstance(i18n_cfg, dict):
            return i18n_cfg
        return None
    return None


def _parse_i18n_languages(
    languages: object, *, fallback_default: str
) -> tuple[set[str], str]:
    locales: set[str] = set()
    default_locale = fallback_default
    if not isinstance(languages, list):
        return locales, default_locale

    for ent in languages:
        if not isinstance(ent, dict):
            continue
        loc = ent.get("locale")
        if not loc:
            continue
        locale = str(loc)
        locales.add(locale)
        if ent.get("default") is True:
            default_locale = locale
    return locales, default_locale


def load_i18n_locales(repo_root: Path) -> tuple[set[str], str]:
    """Load locales from mkdocs.yml i18n config.

    Use the Korean source by default when no locale is configured.
    """
    mkdocs_path = repo_root / "mkdocs.yml"
    fallback: tuple[set[str], str] = (set(), "ko")
    try:
        data = yaml.safe_load(mkdocs_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return fallback
    if not isinstance(data, dict):
        return fallback

    i18n_cfg = _find_i18n_config(data.get("plugins", []) or [])
    if i18n_cfg is None:
        return fallback
    return _parse_i18n_languages(
        i18n_cfg.get("languages", []) or [], fallback_default="ko"
    )


def mirror_locales(default_locale: str) -> tuple[str, str]:
    """Compare the source with English, or Korean when English is primary."""
    return default_locale, "en" if default_locale != "en" else "ko"


def _iter_markdown_files(repo_root: Path, docs_dir: Path) -> Iterable[Path]:
    """Check both full locale trees and shared Markdown at the docs root."""
    locales, default_locale = load_i18n_locales(repo_root)
    other_locales = locales.difference(mirror_locales(default_locale))
    for path in sorted(docs_dir.rglob("*.md")):
        if path.relative_to(docs_dir).parts[0] not in other_locales and path.is_file():
            yield path


def content_lines(text: str) -> Iterable[str]:
    """Yield prose lines, ignoring inline code and fenced examples."""
    fence = ""
    for line in text.splitlines():
        match = _FENCE_RE.match(line)
        if not fence:
            if match:
                fence = match.group(1)
            else:
                yield _INLINE_CODE_RE.sub("", line)
        elif match and match.group(1).startswith(fence) and not line[match.end():].strip():
            fence = ""


def relative_targets(lines: Iterable[str]) -> Iterable[str]:
    """Extract relative file paths from inline links and reference definitions."""
    for line in lines:
        for match in _LINK_RE.finditer(line):
            url = match.group(1) or match.group(2)
            target = unquote(url.split("#", 1)[0].split("?", 1)[0])
            if target and not target.startswith(("/", "{{")) and not _SCHEME_RE.match(target):
                yield target


def _validate_link_target(repo_root: Path, docs_dir: Path, md_file: Path, url: str) -> list[str]:
    if (md_file.parent / url).exists() or (docs_dir / url).exists():
        return []
    return [
        f"Broken link: {md_file.relative_to(repo_root)} -> '{url}' (not found relative to file or docs root)"
    ]


def _validate_tests_paths(md_file: Path, text: str) -> list[str]:
    errors: list[str] = []
    # Enforce new tests tree under tests/qmtl; flag deprecated subtrees
    deprecated = ["tests/runtime/", "tests/sdk/", "tests/services/"]
    for pat in deprecated:
        if pat in text:
            errors.append(
                f"Deprecated tests path in {md_file}: contains '{pat}'. Use 'tests/qmtl/...' instead."
            )
    return errors


def check_docs_links(repo_root: Path, docs_dir: Path) -> list[str]:
    errors: list[str] = []
    for md in _iter_markdown_files(repo_root, docs_dir):
        text = md.read_text(encoding="utf-8")

        # Markdown link targets
        for url in relative_targets(content_lines(text)):
            errors.extend(_validate_link_target(repo_root, docs_dir, md, url))

        # Tests path policy
        errors.extend(_validate_tests_paths(md, text))

    return errors


def main(argv: list[str]) -> int:
    repo_root = Path(__file__).resolve().parents[1]
    docs_dir = repo_root / "docs"
    if not docs_dir.exists():
        print("docs/ directory not found", file=sys.stderr)
        return 2
    errors = check_docs_links(repo_root, docs_dir)
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        return 1
    print("Docs link/path check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
