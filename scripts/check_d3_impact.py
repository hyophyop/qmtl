"""Compare direct documentation links and the same links plus Concept ID evidence."""
from __future__ import annotations

import json
import re
from pathlib import Path
from time import perf_counter

from .check_design_drift import _extract_traceability_entries

ROOT = Path(__file__).resolve().parents[1]
PLAN = json.loads((ROOT / "contracts/d3-impact.json").read_text())
DOC = ROOT / "docs/ko/architecture/time.md"


def links() -> set[str]:
    direct = set(re.findall(r"\]\(([^)#]+\.md)", DOC.read_text()))
    return {str(p.resolve().relative_to(ROOT)) for p in [DOC, *(DOC.parent / x for x in direct)]}


def concept() -> set[str]:
    found = links()
    for lc in ["ko", "en"]:
        base = ROOT / "docs" / lc / "architecture"
        entries = _extract_traceability_entries(base / "implementation_traceability.md")
        entry, = [e for e in entries if e["concept_id"] == PLAN["rule"]]
        found.add(str((base / entry["source_doc"]).relative_to(ROOT)))
        found.update(entry["code"] + entry["tests"])
    return found


def main() -> None:
    required = set(PLAN["review"])
    controls = set(PLAN["controls"])
    missing = [p for p in required | controls if not (ROOT / p).is_file()]
    if missing or not required.isdisjoint(controls):
        raise ValueError(f"invalid impact panel: {missing}")
    for strategy in [links, concept]:
        start = perf_counter()
        actual = strategy()
        elapsed = perf_counter() - start
        if elapsed > PLAN["budget_seconds_per_check"]:
            raise TimeoutError(strategy.__name__)
        print(json.dumps({"strategy": strategy.__name__, "seconds": round(elapsed, 5),
                          "missed": sorted(required - actual),
                          "unnecessary": sorted(actual & controls)}))


if __name__ == "__main__":
    main()
