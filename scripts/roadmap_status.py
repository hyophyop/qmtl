"""Read QMTL's tracked roadmap and its GitHub issues, PRs and branches. No writes."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_design_drift import (
    VALID_TRACEABILITY_STATUSES,
    _collect_traceability_docs,
    check_design_drift,
)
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


DETAIL = """
    state url
    issues(first:100) {
      pageInfo { hasNextPage }
      nodes { number state stateReason body url comments(last:1) { nodes { url } } }
    }
    pullRequests(first:20) {
      pageInfo { hasNextPage }
      nodes {
        number headRefName baseRefName state url mergeCommit { oid }
        reviewThreads(first:100) {
          pageInfo { hasNextPage }
          nodes { isResolved comments(first:1) { nodes { url } } }
        }
      }
    }
"""


def fetch(stages):
    branches = "".join(
        f'{alias}:ref(qualifiedName:"refs/heads/{name}")'
        "{target{oid ... on Commit{statusCheckRollup{state}}}}"
        for alias, name in BRANCHES.items()
    )
    data = "".join(f"{s.label}:milestone(number:{s.number}){{...Stage}}" for s in stages)
    extra = """
        milestones(first:100,states:[OPEN,CLOSED]){pageInfo{hasNextPage} nodes{number title state}}
        issues(first:100,states:OPEN){pageInfo{hasNextPage} nodes{number url}}
        pullRequests(first:100,states:OPEN,baseRefName:"next"){pageInfo{hasNextPage} nodes{number url}}
    """
    owner, name = REPO.split("/")
    query = f'query{{repository(owner:"{owner}",name:"{name}"){{' + branches + data + extra + "}}"
    query += "fragment Stage on Milestone{" + DETAIL + "}"
    raw = subprocess.check_output(["gh", "api", "graphql", "-f", "query=" + query], cwd=ROOT)
    return json.loads(raw)["data"]["repository"]


def nodes(page):
    if page["pageInfo"]["hasNextPage"]:
        raise ValueError(
            "Partial result from GitHub. Inspect the full list with gh api before resuming."
        )
    return page["nodes"]


def issue_progress(row):
    pending = re.findall(r"^- \[ \] (.+)$", row["body"], flags=re.M)
    comments = row["comments"]["nodes"]
    return dict(
        number=row["number"],
        url=row["url"],
        state=row["state"],
        reason=row["stateReason"],
        latest=comments[0]["url"] if comments else None,
        unchecked=pending,
    )


def status(stage, item):
    if not item:
        raise ValueError(f"Missing milestone {stage.number}")
    issues = {r["number"]: issue_progress(r) for r in nodes(item["issues"])}
    pulls = []
    for p in nodes(item["pullRequests"]):
        open_reviews = [
            (t["comments"]["nodes"][0]["url"] if t["comments"]["nodes"] else p["url"])
            for t in nodes(p["reviewThreads"])
            if not t["isResolved"]
        ]
        pulls.append(
            dict(
                number=p["number"],
                state=p["state"],
                url=p["url"],
                head=p["headRefName"],
                base=p["baseRefName"],
                merge=p["mergeCommit"]["oid"] if p["state"] == "MERGED" and p["mergeCommit"] else None,
                unresolved=open_reviews,
            )
        )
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


def report(stages, remote):
    progress = [status(s, remote[s.label]) for s in stages]
    known = {n for s in stages for n in s.issues}
    pulls = {p["number"] for s in progress for p in s["pulls"]}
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
        if "branches" not in data:
            for key, ids in data["design"].items():
                for concept in ids:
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
    opts = parser.parse_args()
    data = {"design": design_coverage()}
    if not opts.design_only:
        stages = roadmap()
        data.update(report(stages, fetch(stages)))
        data["history"] = history(ROOT, data)
    print(json.dumps(data, ensure_ascii=False, indent=2) if opts.json else "\n".join(lines(data)))


if __name__ == "__main__":
    main()
