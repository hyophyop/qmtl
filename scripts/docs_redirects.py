"""MkDocs redirects for design topics with a direct successor in both languages."""

from __future__ import annotations

from os.path import relpath
from pathlib import Path
from typing import Any


MOVED_TOPICS = {
    "architecture": "architecture/architecture",
    "architecture/capability_map": "architecture/architecture",
    "architecture/dag-manager": "architecture/computation",
    "guides/migration_nodeid_blake3": "architecture/computation",
    "architecture/documentation_system": "design",
    "architecture/core_loop_world_automation": "contracts/core_loop",
    "architecture/execution_state": "architecture/execution",
    "architecture/rebalancing_contract": "architecture/portfolio",
    "contracts": "contracts/core_loop",
    "contracts/world_lifecycle": "contracts/core_loop",
    "design/labeling_contract": "architecture/semantic_types",
    "getting-started/workflow": "contracts/core_loop",
    "guides/strategy_workflow": "contracts/core_loop",
    "guides/temporal_alignment": "architecture/time",
}


def _redirect(target: str) -> str:
    return (
        '<!doctype html><meta charset="utf-8"><title>QMTL</title>\n'
        '<meta name="robots" content="noindex">\n'
        f'<link rel="canonical" href="{target}">\n'
        f'<meta http-equiv="refresh" content="0; url={target}">\n'
        f'<a href="{target}">QMTL</a>\n'
    )


def on_post_build(config: Any) -> None:
    """Keep bookmarks working without publishing a second copy or search entry."""
    root = Path(config.site_dir)
    for site in (root, root / "en"):
        if not (site / "index.html").is_file():
            continue
        for old, new in MOVED_TOPICS.items():
            source = site / old / "index.html"
            destination = site / new / "index.html"
            if not destination.is_file():
                raise FileNotFoundError(destination)
            target = Path(relpath(destination.parent, source.parent)).as_posix() + "/"
            page = _redirect(target)
            if source.exists() and source.read_text(encoding="utf-8") != page:
                raise ValueError(f"Moved topic would overwrite a published page: {source}")
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(page, encoding="utf-8")
