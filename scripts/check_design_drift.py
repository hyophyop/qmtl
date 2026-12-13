#!/usr/bin/env python3
"""Compare architecture revisions against contracts/architecture.toml.

Check both locale trees and their concept ownership and implementation evidence.

Exit codes:
- 0: Passed
- 1: Warning-only result
- 2: Hard failure (missing/mismatched versions or missing required docs)

Set ``DRIFT_STRICT=1`` to treat warnings as failures.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

if __name__ == "__main__" and not __package__:
    import check_docs_links as links
    from design_versions import load_versions
else:
    from scripts import check_docs_links as links
    from scripts.design_versions import load_versions


ROOT = Path(__file__).resolve().parents[1]
TRACEABILITY_DOC_STEM = "implementation_traceability"
VALID_TRACEABILITY_STATUSES = {
    "normative-only",
    "planned",
    "partial",
    "implemented",
}


def _architecture_dir(root: Path, locale: str) -> Path:
    return root / "docs" / locale / "architecture"


def _read_front_matter(path: Path) -> dict[str, str]:
    """Parse a minimal YAML front-matter block into a dict.

    Only supports simple ``key: value`` pairs (strings). Stops at the second
    ``---``. Returns an empty dict when no front-matter is present.
    """
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text.startswith("---\n"):
        return {}
    lines = text.splitlines()[1:]
    out: dict[str, str] = {}
    for line in lines:
        if line.strip() == "---":
            break
        m = re.match(r"^([A-Za-z0-9_\-]+):\s*(.*)$", line)
        if m:
            key, value = m.group(1), m.group(2).strip()
            out[key] = value
    return out


def _extract_concept_ids(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    matches = re.findall(r"Concept ID:\s*`?([A-Z0-9][A-Z0-9\-]+)`?", text)
    return matches


def _collect_normative_concepts(
    locale_docs: dict[str, dict[str, Path]]
) -> tuple[bool, dict[str, dict[str, str]], list[str]]:
    active = False
    errors: list[str] = []
    concepts_by_locale: dict[str, dict[str, str]] = {}

    for locale, docs_by_stem in locale_docs.items():
        concepts: dict[str, str] = {}
        for stem, path in docs_by_stem.items():
            ids = _extract_concept_ids(path)
            if not ids:
                errors.append(f"[{locale}] Normative doc {path} is missing Concept ID markers")
                continue
            active = True
            seen_in_doc: set[str] = set()
            for concept_id in ids:
                if concept_id in seen_in_doc:
                    errors.append(
                        f"[{locale}] Duplicate Concept ID {concept_id!r} found in {path}"
                    )
                    continue
                seen_in_doc.add(concept_id)
                if concept_id in concepts and concepts[concept_id] != stem:
                    errors.append(
                        f"[{locale}] Concept ID {concept_id!r} is declared in both "
                        f"{concepts[concept_id]!r} and {stem!r}"
                    )
                    continue
                concepts[concept_id] = stem
        concepts_by_locale[locale] = concepts

    if active and concepts_by_locale:
        reference_locale, reference_concepts = next(iter(concepts_by_locale.items()))
        reference_ids = set(reference_concepts)
        for locale, concepts in concepts_by_locale.items():
            ids = set(concepts)
            missing = sorted(reference_ids - ids)
            extra = sorted(ids - reference_ids)
            if missing:
                errors.append(
                    f"[{locale}] Missing Concept IDs present in {reference_locale}: {', '.join(missing)}"
                )
            if extra:
                errors.append(
                    f"[{locale}] Extra Concept IDs not present in {reference_locale}: {', '.join(extra)}"
                )
            for concept_id in sorted(reference_ids & ids):
                if concepts[concept_id] != reference_concepts[concept_id]:
                    errors.append(
                        f"[{locale}] Concept ID {concept_id!r} maps to {concepts[concept_id]!r}, "
                        f"but {reference_locale} maps it to {reference_concepts[concept_id]!r}"
                    )
    return active, concepts_by_locale, errors


def _extract_traceability_entries(path: Path) -> list[dict[str, object]]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    matches = re.findall(r"```ya?ml\n(.*?)```", text, flags=re.DOTALL)
    for block in matches:
        if "traceability:" not in block:
            continue
        try:
            payload = yaml.safe_load(block) or {}
        except Exception as exc:
            raise RuntimeError(f"Failed to parse traceability YAML in {path}: {exc}") from exc
        entries = payload.get("traceability")
        if not isinstance(entries, list):
            raise RuntimeError(
                f"Traceability YAML in {path} must contain a 'traceability' list"
            )
        normalized: list[dict[str, object]] = []
        for raw in entries:
            if not isinstance(raw, dict):
                raise RuntimeError(f"Invalid traceability entry in {path}: {raw!r}")
            concept_id = str(raw.get("concept_id", "")).strip()
            source_doc = str(raw.get("source_doc", "")).strip()
            status = str(raw.get("status", "")).strip()
            code = raw.get("code") or []
            tests = raw.get("tests") or []
            if not isinstance(code, list) or not isinstance(tests, list):
                raise RuntimeError(
                    f"Traceability entry {concept_id or '<unknown>'} in {path} must use list-valued code/tests"
                )
            normalized.append(
                {
                    "concept_id": concept_id,
                    "source_doc": source_doc,
                    "status": status,
                    "code": [str(item).strip() for item in code if str(item).strip()],
                    "tests": [str(item).strip() for item in tests if str(item).strip()],
                }
            )
        return normalized
    raise RuntimeError(f"No traceability YAML block found in {path}")


def _collect_traceability_docs(
    root: Path,
    required_locales: tuple[str, ...],
) -> tuple[dict[str, dict[str, dict[str, object]]], list[str]]:
    docs: dict[str, dict[str, dict[str, object]]] = {}
    errors: list[str] = []
    for locale in required_locales:
        path = _architecture_dir(root, locale) / (
            f"{TRACEABILITY_DOC_STEM}.md"
        )
        if not path.exists():
            errors.append(f"[{locale}] Missing traceability doc: {path}")
            continue
        try:
            entries = _extract_traceability_entries(path)
        except RuntimeError as exc:
            errors.append(f"[{locale}] {exc}")
            continue
        by_id: dict[str, dict[str, object]] = {}
        for entry in entries:
            concept_id = str(entry.get("concept_id", "")).strip()
            if not concept_id:
                errors.append(f"[{locale}] Traceability doc {path} has an entry without concept_id")
                continue
            if concept_id in by_id:
                errors.append(
                    f"[{locale}] Duplicate traceability entry for Concept ID {concept_id!r} in {path}"
                )
                continue
            by_id[concept_id] = entry
        docs[locale] = by_id
    return docs, errors


def _validate_traceability(
    root: Path,
    concepts_by_locale: dict[str, dict[str, str]],
    traceability_docs: dict[str, dict[str, dict[str, object]]],
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if not concepts_by_locale:
        return errors, warnings

    for locale, concepts in concepts_by_locale.items():
        entries = traceability_docs.get(locale, {})
        missing = sorted(set(concepts) - set(entries))
        extra = sorted(set(entries) - set(concepts))
        if missing:
            errors.append(
                f"[{locale}] Missing traceability entries for Concept IDs: {', '.join(missing)}"
            )
        if extra:
            errors.append(
                f"[{locale}] Traceability entries reference unknown Concept IDs: {', '.join(extra)}"
            )

        for concept_id, source_stem in sorted(concepts.items()):
            entry = entries.get(concept_id)
            if entry is None:
                continue
            source_doc = str(entry.get("source_doc", "")).strip()
            expected_source = f"{source_stem}.md"
            if source_doc != expected_source:
                errors.append(
                    f"[{locale}] Traceability entry {concept_id!r} references source_doc={source_doc!r}, "
                    f"expected {expected_source!r}"
                )
            status = str(entry.get("status", "")).strip()
            if status not in VALID_TRACEABILITY_STATUSES:
                errors.append(
                    f"[{locale}] Traceability entry {concept_id!r} uses invalid status {status!r}"
                )
                continue

            code_paths = [Path(p) for p in entry.get("code", [])]  # type: ignore[arg-type]
            test_paths = [Path(p) for p in entry.get("tests", [])]  # type: ignore[arg-type]

            if status == "implemented":
                if not code_paths:
                    errors.append(
                        f"[{locale}] Implemented Concept ID {concept_id!r} must list at least one code path"
                    )
                if not test_paths:
                    errors.append(
                        f"[{locale}] Implemented Concept ID {concept_id!r} must list at least one test path"
                    )
            if status == "partial" and not code_paths:
                errors.append(
                    f"[{locale}] Partial Concept ID {concept_id!r} must list at least one code path"
                )

            for label, paths in (("code", code_paths), ("test", test_paths)):
                for rel_path in paths:
                    abs_path = root / rel_path
                    if not abs_path.exists():
                        errors.append(
                            f"[{locale}] Traceability entry {concept_id!r} references missing {label} path: {rel_path}"
                        )

    if traceability_docs:
        reference_locale, reference_entries = next(iter(traceability_docs.items()))
        reference_ids = set(reference_entries)
        for locale, entries in traceability_docs.items():
            ids = set(entries)
            for concept_id in sorted(reference_ids & ids):
                if entries[concept_id] != reference_entries[concept_id]:
                    errors.append(
                        f"[{locale}] Traceability entry {concept_id!r} differs from {reference_locale}"
                    )
            missing = sorted(reference_ids - ids)
            extra = sorted(ids - reference_ids)
            if missing:
                errors.append(
                    f"[{locale}] Traceability doc is missing Concept IDs present in {reference_locale}: {', '.join(missing)}"
                )
            if extra:
                errors.append(
                    f"[{locale}] Traceability doc has extra Concept IDs not present in {reference_locale}: {', '.join(extra)}"
                )
    return errors, warnings


def _collect_locale_docs(
    root: Path, required_locales: tuple[str, ...]
) -> tuple[dict[str, dict[str, Path]], list[str]]:
    locale_docs: dict[str, dict[str, Path]] = {}
    errors: list[str] = []
    for locale in required_locales:
        arch_dir = _architecture_dir(root, locale)
        if arch_dir.exists():
            docs = sorted(arch_dir.rglob("*.md"))
            nested = [doc for doc in docs if doc.parent != arch_dir]
            if nested:
                nested_list = ", ".join(str(path) for path in nested)
                errors.append(
                    f"[{locale}] Nested architecture docs are not supported by design drift check: {nested_list}"
                )
            locale_docs[locale] = {
                md.stem: md for md in docs if md.parent == arch_dir
            }
            continue
        errors.append(f"[{locale}] Missing architecture docs directory: {arch_dir}")
    return locale_docs, errors


def _doc_version_issues(
    locale: str, md: Path, *, expected_ver: str | None, doc_ver: str | None
) -> tuple[str | None, str | None]:
    if expected_ver is None and doc_ver is not None:
        return (
            f"[{locale}] Doc {md} declares spec_version={doc_ver} but no matching revision in contracts/architecture.toml",
            None,
        )
    if expected_ver is not None and doc_ver is None:
        return None, (
            f"[{locale}] Doc {md} missing spec_version; expected {expected_ver} in front-matter"
        )
    if expected_ver is not None and doc_ver is not None and expected_ver != doc_ver:
        return None, f"[{locale}] Version mismatch for {md}: docs={doc_ver} vs manifest={expected_ver}"
    return None, None


def _collect_doc_version_issues(
    locale_docs: dict[str, dict[str, Path]], arch_spec_versions: dict[str, str]
) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    errors: list[str] = []
    for locale, docs_by_stem in locale_docs.items():
        for stem, md in docs_by_stem.items():
            doc_ver = _read_front_matter(md).get("spec_version")
            warning, error = _doc_version_issues(
                locale, md, expected_ver=arch_spec_versions.get(stem), doc_ver=doc_ver
            )
            if warning:
                warnings.append(warning)
            if error:
                errors.append(error)
    return errors, warnings


def _missing_spec_doc_errors(
    root: Path,
    locale_docs: dict[str, dict[str, Path]],
    arch_spec_versions: dict[str, str],
) -> list[str]:
    errors: list[str] = []
    for stem, expected_ver in sorted(arch_spec_versions.items()):
        for locale, docs_by_stem in locale_docs.items():
            if stem in docs_by_stem:
                continue
            expected_doc = (
                _architecture_dir(root, locale) / f"{stem}.md"
            )
            errors.append(
                f"[{locale}] Missing architecture doc for spec key '{stem}': expected {expected_doc} (spec_version={expected_ver})"
            )
    return errors


def _build_result(
    errors: list[str], warnings: list[str], *, strict: bool
) -> tuple[int, str]:
    if errors:
        msg = [
            "Design drift check failed:",
            *errors,
        ]
        if warnings:
            msg.extend(["", "Additional warnings:", *warnings])
        return 2, "\n".join(msg)
    if warnings:
        msg = [
            "Design drift check warnings:",
            *warnings,
            "Set DRIFT_STRICT=1 to fail on warnings.",
        ]
        return (2 if strict else 1), "\n".join(msg)
    return 0, "Design drift check passed"


def check_design_drift(root: Path = ROOT) -> tuple[int, str]:
    try:
        arch_spec_versions = load_versions(root)
    except ValueError as exc:
        return 2, str(exc)
    try:
        _, default = links.load_i18n_locales(root)
    except (OSError, yaml.YAMLError) as exc:
        return 2, f"Failed to parse mkdocs.yml i18n configuration: {exc}"

    required_locales = links.mirror_locales(default)
    locale_docs, errors = _collect_locale_docs(root, required_locales)
    doc_errors, warnings = _collect_doc_version_issues(locale_docs, arch_spec_versions)
    errors.extend(doc_errors)
    errors.extend(_missing_spec_doc_errors(root, locale_docs, arch_spec_versions))

    sources: dict[str, dict[str, Path]] = {}
    for locale, architecture in locale_docs.items():
        sources[locale] = {
            stem: path for stem, path in architecture.items()
            if stem != TRACEABILITY_DOC_STEM
        }
        contracts = _architecture_dir(root, locale).parent / "contracts"
        for path in sorted(contracts.glob("*.md")):
            if path.stem in sources[locale]:
                errors.append(f"[{locale}] Ambiguous source_doc filename: {path.name}")
            else:
                sources[locale][path.stem] = path

    has_concepts, concepts_by_locale, concept_errors = _collect_normative_concepts(sources)
    if has_concepts or any(TRACEABILITY_DOC_STEM in docs for docs in locale_docs.values()):
        errors.extend(concept_errors)
        traceability_docs, traceability_errors = _collect_traceability_docs(
            root, required_locales
        )
        errors.extend(traceability_errors)
        traceability_doc_errors, traceability_warnings = _validate_traceability(
            root, concepts_by_locale, traceability_docs
        )
        errors.extend(traceability_doc_errors)
        warnings.extend(traceability_warnings)

    strict = os.getenv("DRIFT_STRICT", "0") == "1"
    return _build_result(errors, warnings, strict=strict)


def main() -> int:
    code, msg = check_design_drift()
    print(msg)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
