"""Compare the immutable M46 classification to current local design status."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from scripts.roadmap_history import URL

BASE = "d4c2fd54c30bc8ded93f80bd25535c74981d23f7"
CATEGORIES = {
    "ko": {"구현": "implementation", "검증": "verification"},
    "en": {"Implementation": "implementation", "Verification": "verification"},
}
RULE = re.compile(
    r"^\| \[`([A-Z0-9-]+)`\]\((\.\./(?:architecture|contracts)/[a-z_]+\.md)\) "
    rf"\| (\w+(?:→\w+)?) \[#(\d+)\]\({URL}/issues/\4\) "
    rf"\| \[[^]]+\]\({URL}/blob/{BASE}/([^()]+)\) [^|]+ \| [^|]+ \|$"
)


def classification(text: str, locale: str, owners: dict[int, str]):
    rows = {}
    stage = None
    for line in text.splitlines():
        if label := re.match(r"^## (M\d+) ", line):
            stage = label[1]
        elif line.startswith("| [`"):
            match = RULE.fullmatch(line)
            if not match:
                raise ValueError(f"Malformed audit row in {locale}")
            concept, doc, category, issue, source = match.groups()
            initial, _, correction = category.partition("→")
            labels = CATEGORIES[locale]
            if initial not in labels or (correction and correction not in labels) or initial == correction:
                raise ValueError(f"Unknown or redundant category for {concept}")
            if concept in rows or stage is None or owners.get(int(issue)) != stage:
                raise ValueError(f"Wrong or repeated audit assignment for {concept}")
            rows[concept] = {
                "initial": labels[initial],
                "required": labels[correction or initial],
                "stage": stage,
                "issue": int(issue),
                "design": doc,
                "baseline": source,
            }
    return rows


def audit(root: Path, owners: dict[int, str], statuses: dict[str, list[str]]):
    ko, en = (
        classification(
            (root / "docs" / locale / "verification/design_audit.md").read_text(),
            locale,
            owners,
        )
        for locale in ("ko", "en")
    )
    if ko != en or Counter(row["initial"] for row in ko.values()) != {
        "implementation": 21,
        "verification": 21,
    }:
        raise ValueError("Missing or inconsistent M46 design audit")
    corrected = {rule for rule, row in ko.items() if row["initial"] != row["required"]}
    if corrected != {"CAP-EXECUTION-ADAPTERS"}:
        raise ValueError("Missing or unexpected change to the M46 findings")
    current = {rule: name for name, rules in statuses.items() for rule in rules}
    if not ko.keys() <= current.keys():
        raise ValueError("Unknown rule in M46 design audit")
    return {rule: {**row, "current": current[rule]} for rule, row in ko.items()}
