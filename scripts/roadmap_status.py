"""Read QMTL's tracked roadmap and its GitHub issues, PRs and branches. No writes."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_design_drift import (
    VALID_TRACEABILITY_STATUSES,
    _collect_traceability_docs,
    check_design_drift,
)
from scripts.design_audit import audit
from scripts.roadmap_github import ReadError, Review, fetch, nodes, pending, review_links
from scripts.roadmap_history import BRANCHES, REPO, URL, history, history_lines

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Stage:
    label: str
    number: int
    issues: tuple[int, ...]


def assignments(text: str) -> tuple[Stage, ...]:
    """Only the milestone line assigns work. Other links are dependencies."""
    parts = re.split(r"^## (M[1-9]\d*)\s*$", text, flags=re.M)
    stages = []
    assigned = set()
    for label, body in zip(parts[1::2], parts[2::2], strict=True):
        line = body.strip().splitlines()[0]
        (milestone,) = re.findall(rf"\({URL}/milestone/(\d+)\)", line)
        issues = tuple(int(s) for s in re.findall(rf"\({URL}/issues/(\d+)\)", line))
        if not issues or len(set(issues) - assigned) != len(issues):
            raise ValueError(f"Missing or repeated issue assignment in {label}")
        assigned.update(issues)
        stages.append(Stage(label, int(milestone), issues))
    if (
        not stages
        or len(stages) != len({s.number for s in stages})
        or len(stages) != len({s.label for s in stages})
    ):
        raise ValueError("Missing or repeated roadmap stage")
    return tuple(stages)


def roadmap():
    ko, en = (
        assignments((ROOT / "docs" / locale / "roadmap.md").read_text()) for locale in ("ko", "en")
    )
    if ko != en:
        raise ValueError("Different assignments in the two roadmaps")
    return ko


def issue_progress(row):
    body = row["body"]
    if not isinstance(body, str):
        raise ReadError("Invalid GitHub issue body.")
    # Avoid a multiline scan of closed checklists that have no unchecked marker.
    pending = re.findall(r"^- \[ \] (.+)$", body, flags=re.M) if "- [ ] " in body else []
    comments = row["comments"]["nodes"]
    return dict(
        number=row["number"],
        url=row["url"],
        state=row["state"],
        reason=row["stateReason"],
        latest=comments[0]["url"] if comments else None,
        unchecked=pending,
    )


@dataclass(frozen=True)
class Pull:
    number: int
    state: str
    url: str
    head: str
    base: str
    merge: str | None
    reviews: tuple[Review, ...]

    @classmethod
    def parse(cls, row):
        number = row["number"]
        if type(number) is not int or number <= 0:
            raise ReadError("Invalid GitHub pull request number.")
        if row["url"] != f"https://github.com/{REPO}/pull/{number}":
            raise ReadError("Mismatched GitHub pull request link.")
        commit = row["mergeCommit"] if row["state"] == "MERGED" else None
        return cls(
            number=number,
            state=row["state"],
            url=row["url"],
            head=row["headRefName"],
            base=row["baseRefName"],
            merge=commit["oid"] if commit else None,
            reviews=pending(row),
        )

    def render(self, links: dict[Review, str]):
        result = dict(
            number=self.number,
            state=self.state,
            url=self.url,
            head=self.head,
            base=self.base,
            merge=self.merge,
            unresolved=[links.get(r, self.url) for r in self.reviews],
        )
        missing = sum(r not in links for r in self.reviews)
        if missing:
            result["unlinked"] = missing
        return result


def status(stage, item):
    if not item:
        raise ReadError(f"Missing milestone {stage.number}.")
    issues = {r["number"]: issue_progress(r) for r in nodes(item["issues"])}
    pulls = [Pull.parse(p) for p in nodes(item["pullRequests"])]
    missing = sorted(set(stage.issues) - issues.keys())
    added = sorted(issues.keys() - set(stage.issues))
    return dict(
        stage=stage.label,
        url=item["url"],
        state=item["state"],
        missing=missing,
        added=added,
        issues=list(issues.values()),
        pulls=pulls,
    )


def outside_stages(stages, milestones):
    # Open issue queries cannot reveal stages completed after this checkout.
    assigned = {(s.label, s.number) for s in stages}
    for item in milestones:
        stage = re.match(r"\s*(M[1-9][0-9]*)(?:\s|$)", item["title"])
        number = item["number"]
        if stage and (stage[1], number) not in assigned:
            yield dict(stage=stage[1], number=number, state=item["state"])


def snapshot(stages, remote):
    progress = [status(s, remote[s.label]) for s in stages]
    known = {n for s in stages for n in s.issues}
    pulls = {p.number for s in progress for p in s["pulls"]}
    return dict(
        branches={
            name: remote[alias]["target"] if remote.get(alias) else None
            for alias, name in BRANCHES.items()
        },
        stages=progress,
        outside=list(outside_stages(stages, nodes(remote["milestones"]))),
        unlisted=[i["url"] for i in nodes(remote["issues"]) if i["number"] not in known]
        + [p["url"] for p in nodes(remote["pullRequests"]) if p["number"] not in pulls],
    )


def pending_reviews(state) -> list[Review]:
    return [r for stage in state["stages"] for p in stage["pulls"] for r in p.reviews]


def report(state, links):
    stages = [
        dict(stage, pulls=[p.render(links) for p in stage["pulls"]])
        for stage in state["stages"]
    ]
    return dict(state, stages=stages)


def design_coverage(root: Path = ROOT):
    """Local checkout only. Milestone closure says nothing about untested scope."""
    code, message = check_design_drift(root)
    if code:
        raise ValueError(message)
    tables, errors = _collect_traceability_docs(root, ("ko", "en"))
    if errors or not tables["ko"] or tables["ko"] != tables["en"]:
        raise ValueError("Missing or inconsistent design traceability")
    groups = {key: [] for key in sorted(VALID_TRACEABILITY_STATUSES)}
    for concept, entry in sorted(tables["ko"].items()):
        groups[entry["status"]].append(concept)
    return groups


def lines(data):
    if "design" in data:
        counts = (f"{key}={len(ids)}" for key, ids in data["design"].items())
        yield "local design " + " ".join(counts)
        if "audit_totals" in data:
            for phase, values in data["audit_totals"].items():
                yield f"M46 {phase} " + " ".join(f"{k}={v}" for k, v in sorted(values.items()))
        for concept, entry in data.get("audit", {}).items():
            yield (
                f"  {entry['stage']} #{entry['issue']} {concept} "
                f"initial={entry['initial']} required={entry['required']} current={entry['current']}"
            )
        if "branches" not in data:
            for key, ids in data["design"].items():
                for concept in ids:
                    if concept not in data.get("audit", {}):
                        yield f"  {key} {concept}"
            return
    for name, head in data["branches"].items():
        if not head:
            yield f"{name} missing"
            continue
        checks = head["statusCheckRollup"]
        yield f"{name} {head['oid'][:12]} checks={checks['state'] if checks else 'unknown'}"
    if "history" in data:
        yield from history_lines(data["history"])
    for stage in data["outside"]:
        yield (
            f"{stage['stage']} {stage['state']} outside local roadmap "
            f"https://github.com/{REPO}/milestone/{stage['number']}"
        )
    for s in data["stages"]:
        rows = s["issues"]
        open_count = sum(r["state"] == "OPEN" for r in rows)
        yield f"{s['stage']} {s['state']} {open_count}/{len(rows)} open {s['url']}"
        if s["added"] or s["missing"]:
            yield f"  milestone only {s['added']}  roadmap only {s['missing']}"
        for p in s["pulls"]:
            merge = (p["merge"] or "")[:12]
            yield f"  {p['state']} {p['head']} → {p['base']} {merge} {p['url']}"
            for review in p["unresolved"]:
                yield f"  unresolved {review}"
            if p.get("unlinked"):
                yield f"  {p['unlinked']} unresolved review links unavailable. Check the PR or retry."
        for r in rows:
            if r["state"] != "CLOSED" or r["unchecked"] or r["reason"] != "COMPLETED":
                yield f"  {r['reason'] or r['state']} {r['latest'] or r['url']}"
                for item in r["unchecked"]:
                    yield "    [ ] " + "".join(c for c in item if c.isprintable())
    for link in data["unlisted"]:
        yield "open outside roadmap " + link


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="Include completed issue links and full SHAs"
    )
    parser.add_argument(
        "--design-only", action="store_true", help="Validate and list local design IDs without GitHub"
    )
    parser.add_argument(
        "--audit", action="store_true", help="Join the M46 findings to current design and issue assignments"
    )
    opts = parser.parse_args()
    data = {"design": design_coverage()}
    if opts.audit or not opts.design_only:
        stages = roadmap()
    if opts.audit:
        owners = {n: stage.label for stage in stages for n in stage.issues}
        try:
            data["audit"] = audit(ROOT, owners, data["design"])
        except (OSError, ValueError) as error:
            parser.error(str(error))
        data["audit_totals"] = {
            phase: Counter(entry[phase] for entry in data["audit"].values())
            for phase in ("initial", "required", "current")
        }
    if not opts.design_only:
        try:
            state = snapshot(stages, fetch(stages))
            links = review_links(pending_reviews(state))
        except (ReadError, KeyError, TypeError) as error:
            detail = str(error) if isinstance(error, ReadError) else "Invalid GitHub status."
            print(
                f"{detail} GitHub status and integration history unavailable. "
                "Check gh access and quota, then retry. Run with --design-only for local design.",
                file=sys.stderr,
            )
            raise SystemExit(1) from error
        data.update(report(state, links))
        data["history"] = history(ROOT, data)
    print(json.dumps(data, ensure_ascii=False, indent=2) if opts.json else "\n".join(lines(data)))


if __name__ == "__main__":
    main()
