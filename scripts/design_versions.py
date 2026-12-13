"""Read design revisions without loading a runtime or evaluating source code."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

MANIFEST = Path("contracts/architecture.toml")


def parse_versions(text: str) -> dict[str, str]:
    data = tomllib.loads(text)
    if not data:
        raise ValueError("expected at least one architecture revision")
    versions: dict[str, str] = {}
    for stem, version in data.items():
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", stem):
            raise ValueError(f"invalid document stem {stem!r}")
        if not isinstance(version, str) or not version.strip() or version != version.strip():
            raise ValueError(f"invalid revision for {stem!r}")
        versions[stem] = version
    return versions


def load_versions(root: Path) -> dict[str, str]:
    try:
        return parse_versions((root / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{MANIFEST}: {exc}") from exc
