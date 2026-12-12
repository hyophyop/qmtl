"""Expected architecture document revisions, independent of runtime support."""

from __future__ import annotations

ARCH_SPEC_VERSIONS: dict[str, str] = {
    "architecture": "v2.0-draft",
    "computation": "v2.0-draft",
    "decision_algebra": "v2.0-draft",
    "design_principles": "v2.0-draft",
    "execution": "v2.0-draft",
    "implementation_traceability": "v2.0-draft",
    "placement": "v2.0-draft",
    "portfolio": "v2.0-draft",
    "sdk": "v2.0-draft",
    "semantic_types": "v2.0-draft",
    "time": "v2.0-draft",
}

__all__ = ["ARCH_SPEC_VERSIONS"]
