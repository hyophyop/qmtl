#!/usr/bin/env python3
"""Check required documents, mirrored paths, headings, links and normative language."""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

if __name__ == "__main__" and not __package__:
    import check_docs_links as links
else:
    from scripts import check_docs_links as links

ROOT = Path(__file__).resolve().parents[1]

# Require explicit counterpart only when a document uses substantial normative
# markers. This avoids false positives in descriptive docs while still catching
# one-sided loss of normative constraints.
NORMATIVE_MIN_REQUIRED = 5

_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+")
_NORMATIVE_EN_RE = re.compile(r"\b(?:must|shall|should)\b", re.IGNORECASE)
_NORMATIVE_KO_RE = re.compile(
    r"(?:"
    r"반드시|"
    r"필수(?:이다|입니다|적이다|적입니다)?|"
    r"권고(?:한다|합니다|됨)?|"
    r"권장(?:한다|합니다|됨)?|"
    r"해야\s*한다|해야\s*합니다|"
    r"하여야\s*한다|하여야\s*합니다|"
    r"해서는\s*안\s*된다|"
    r"하면\s*안\s*된다|"
    r"금지(?:한다|합니다|됨)?"
    r")"
)


def _load_spec_doc_filenames(root: Path) -> tuple[str, ...]:
    """Return architecture doc filenames derived from ARCH_SPEC_VERSIONS."""
    spec_file = root / "qmtl" / "foundation" / "spec.py"
    try:
        ns: dict[str, object] = {}
        code = spec_file.read_text(encoding="utf-8")
        exec(compile(code, str(spec_file), "exec"), ns, ns)
        mapping = ns.get("ARCH_SPEC_VERSIONS", {})
        if not isinstance(mapping, dict):
            return ()
        return tuple(f"{str(key)}.md" for key in mapping.keys())
    except Exception:
        return ()


def _target_docs(root: Path, *locale_roots: Path) -> list[Path]:
    """Require the architecture entry point and all versioned and discovered pages."""
    targets = {Path("architecture/architecture.md")}
    targets.update(Path("architecture") / name for name in _load_spec_doc_filenames(root))
    for directory in locale_roots:
        targets.update(
            path.relative_to(directory) for path in directory.rglob("*.md") if path.is_file()
        )
    return sorted(targets)


class _Document(NamedTuple):
    headings: tuple[int, ...]
    targets: frozenset[str]
    normative: int


def _document(text: str) -> _Document:
    lines = tuple(links.content_lines(text))
    headings = tuple(
        len(match.group(1)) for line in lines if (match := _HEADING_RE.match(line))
    )
    targets = frozenset(
        target for target in links.relative_targets(lines) if target.endswith(".md")
    )
    normative = sum(
        len(_NORMATIVE_EN_RE.findall(line)) + len(_NORMATIVE_KO_RE.findall(line))
        for line in lines
    )
    return _Document(headings, targets, normative)


def _format_levels(levels: tuple[int, ...], limit: int = 24) -> str:
    if not levels:
        return "<none>"
    compact = [f"H{lvl}" for lvl in levels]
    if len(compact) <= limit:
        return " ".join(compact)
    prefix = " ".join(compact[:limit])
    return f"{prefix} ... ({len(compact)} total)"


def _missing_mirror_error(
    filename: str,
    primary_file: Path,
    counterpart_file: Path,
    *,
    primary_locale: str,
    counterpart_locale: str,
) -> str | None:
    missing: list[str] = []
    if not primary_file.is_file():
        missing.append(str(primary_file))
    if not counterpart_file.is_file():
        missing.append(str(counterpart_file))
    if not missing:
        return None
    return (
        f"Missing mirrored file for {filename} ({primary_locale}<->{counterpart_locale}): "
        f"create missing counterpart(s): {', '.join(missing)}"
    )


def _heading_mismatch_error(
    filename: str,
    primary: _Document,
    counterpart: _Document,
    *,
    primary_locale: str,
    counterpart_locale: str,
) -> str | None:
    primary_levels = primary.headings
    counterpart_levels = counterpart.headings
    if primary_levels == counterpart_levels:
        return None

    mismatch_pos = next(
        (
            idx
            for idx, (primary_lvl, counterpart_lvl) in enumerate(
                zip(primary_levels, counterpart_levels), start=1
            )
            if primary_lvl != counterpart_lvl
        ),
        min(len(primary_levels), len(counterpart_levels)) + 1,
    )
    pos_desc = f"mismatch at heading #{mismatch_pos}" if mismatch_pos else "unknown mismatch"
    return (
        "Heading level sequence mismatch for "
        f"{filename} ({pos_desc}). "
        f"{primary_locale}={_format_levels(primary_levels)} | "
        f"{counterpart_locale}={_format_levels(counterpart_levels)} "
        "(H1–H6 sequence must match exactly)."
    )


def _normative_parity_messages(
    filename: str,
    primary: _Document,
    counterpart: _Document,
    *,
    primary_locale: str,
    counterpart_locale: str,
) -> tuple[str | None, str | None]:
    primary_normative = primary.normative
    counterpart_normative = counterpart.normative
    max_normative = max(primary_normative, counterpart_normative)
    min_normative = min(primary_normative, counterpart_normative)
    if max_normative >= NORMATIVE_MIN_REQUIRED and min_normative == 0:
        return (
            "Normative marker presence mismatch for "
            f"{filename}: {primary_locale}={primary_normative}, "
            f"{counterpart_locale}={counterpart_normative}. "
            "When one locale uses substantial normative markers, "
            "the mirrored locale must also include normative markers.",
            None,
        )
    if abs(primary_normative - counterpart_normative) > 6:
        return (
            None,
            "Normative marker count differs noticeably for "
            f"{filename}: {primary_locale}={primary_normative}, "
            f"{counterpart_locale}={counterpart_normative}. "
            "Review translation parity for normative language usage.",
        )
    return None, None


def check_i18n_core_parity(root: Path = ROOT) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for parity violations."""
    errors: list[str] = []
    warnings: list[str] = []
    docs_root = root / "docs"
    _, default = links.load_i18n_locales(root)
    primary_locale, counterpart_locale = links.mirror_locales(default)
    primary_dir = docs_root / primary_locale
    counterpart_dir = docs_root / counterpart_locale

    for relative in _target_docs(root, primary_dir, counterpart_dir):
        filename = relative.as_posix()
        primary_file = primary_dir / relative
        counterpart_file = counterpart_dir / relative

        missing_error = _missing_mirror_error(
            filename,
            primary_file,
            counterpart_file,
            primary_locale=primary_locale,
            counterpart_locale=counterpart_locale,
        )
        if missing_error:
            errors.append(missing_error)
            continue

        primary = _document(primary_file.read_text(encoding="utf-8"))
        counterpart = _document(counterpart_file.read_text(encoding="utf-8"))
        heading_error = _heading_mismatch_error(
            filename,
            primary,
            counterpart,
            primary_locale=primary_locale,
            counterpart_locale=counterpart_locale,
        )
        if heading_error:
            errors.append(heading_error)

        if primary.targets != counterpart.targets:
            errors.append(
                f"Relative Markdown links differ for {filename}. "
                f"Only in {primary_locale}: {sorted(primary.targets - counterpart.targets)}. "
                f"Only in {counterpart_locale}: {sorted(counterpart.targets - primary.targets)}."
            )

        normative_error, normative_warning = _normative_parity_messages(
            filename,
            primary,
            counterpart,
            primary_locale=primary_locale,
            counterpart_locale=counterpart_locale,
        )
        if normative_error:
            errors.append(normative_error)
        elif normative_warning:
            warnings.append(normative_warning)

    return errors, warnings


def main(root: Path = ROOT) -> int:
    errors, warnings = check_i18n_core_parity(root)
    if errors:
        print("i18n documentation parity check failed:")
        for error in errors:
            print(f"- {error}")
        print()
        print("Suggested fixes:")
        print("- Add missing mirrored files under both locale directories.")
        print("- Match all heading levels and relative Markdown link targets.")
        print("- Ensure normative markers exist in both locales for normative documents.")
        return 1

    if warnings:
        print("i18n documentation parity warnings:")
        for warning in warnings:
            print(f"- {warning}")

    print("i18n documentation parity check passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
