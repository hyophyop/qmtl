"""Reconcile local integration records with a single read of the GitHub tracker."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess

REPO = "hyophyop/qmtl"
URL = re.escape(f"https://github.com/{REPO}")
BRANCHES = {"baseline": "next", "development": "codex/next-core"}
OID = re.compile("[0-9a-f]{40}")
_STAGE = re.compile(r"^\|\s*(M[1-9]\d*)\s*\|")
_LINKS = re.compile(
    rf"\s*\[#([1-9]\d*)\]\({URL}/pull/\1\)\s*\|"
    rf"\s*\[([0-9a-f]{{7,40}})\]\({URL}/commit/([0-9a-f]{{40}})\)\s*\|"
    r"\s*\[[^]]+\]\(([\w./-]+\.md)\)\s*\|\s*"
)


@dataclass(frozen=True)
class Record:
    number: int
    merge: str
    document: str


def read_records(locale: Path) -> dict[str, Record | str]:
    """Each locale owns its verification pages, including links to sibling contracts."""
    file = locale / "verification/progress.md"
    if not file.is_file():
        return {}
    rows = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        stage = _STAGE.match(line)
        if not stage:
            continue
        label = stage[1]
        links = _LINKS.fullmatch(line, stage.end())
        if label in rows:
            rows[label] = "duplicate"
        elif not links or not links[3].startswith(links[2]):
            rows[label] = "invalid"
        else:
            path = (file.parent / links[4]).resolve()
            if not path.is_relative_to(locale.resolve()) or not path.is_file():
                rows[label] = "document"
            else:
                rows[label] = Record(int(links[1]), links[3], links[4])
    return rows


@dataclass(frozen=True)
class History:
    commits: frozenset[str]
    complete: bool

    def contains(self, merge: str) -> str:
        if merge in self.commits:
            return "included"
        return "absent" if self.complete else "unknown"


UNAVAILABLE = History(frozenset(), False)


def _git(root: Path, *args: str) -> list[str]:
    result = subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", *args],
        cwd=root,
        capture_output=True,
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),
    )
    return result.stdout.decode("ascii").splitlines() if result.returncode == 0 else []


def read_histories(root: Path, branches: dict) -> tuple[str | None, dict[str, History]]:
    """Use the tips in the same GitHub response even if tracking refs are stale."""
    repo = (root / ".git").exists()
    state = _git(root, "rev-parse", "--is-shallow-repository", "HEAD") if repo else []
    shallow, head = state if len(state) == 2 else ("true", None)
    tips = {"HEAD": head, **{name: branch and branch["oid"] for name, branch in branches.items()}}
    histories = {}
    for oid in set(tips.values()):
        if head and oid and OID.fullmatch(oid):
            commits = _git(root, "rev-list", oid)
            if commits:
                histories[oid] = History(frozenset(commits), shallow == "false")
    return head, {name: histories.get(oid, UNAVAILABLE) for name, oid in tips.items()}


def compare_records(stage: dict, records: dict, histories: dict[str, History]) -> dict:
    label = stage["stage"]
    merged = {
        pr["number"]: pr["merge"]
        for pr in stage["pulls"]
        if pr["state"] == "MERGED"
        and pr["base"] == BRANCHES["baseline"]
        and pr["head"] == BRANCHES["development"]
    }
    entries = {lang: rows.get(label) for lang, rows in records.items()}
    closed = stage["state"] == "CLOSED"
    issues = []
    reachability = {}
    if not merged:
        if closed or any(entries.values()):
            issues.append("missing_merge")
    else:
        # When a milestone has several PRs, the table identifies the integration PR.
        matches = {
            r.number for r in entries.values() if isinstance(r, Record) and r.number in merged
        }
        if len(merged) == 1:
            (number,) = merged
        elif len(matches) == 1:
            (number,) = matches
        else:
            return dict(issues=["ambiguous_merge"], reachability={})
        merge = merged[number]
        reachability = {name: h.contains(merge) for name, h in histories.items()}
        if not closed and not any(entries.values()):
            issues.append("record_pending")
        else:
            documents = set()
            for lang, entry in entries.items():
                if not isinstance(entry, Record):
                    issues.append(f"{lang}:{entry or 'missing'}")
                    continue
                if entry.number != number:
                    issues.append(f"{lang}:pr")
                if entry.merge != merge:
                    issues.append(f"{lang}:commit")
                documents.add(entry.document)
            if len(documents) > 1:
                issues.append("different_documents")
    return dict(issues=issues, reachability=reachability)


def history(root: Path, data: dict) -> dict:
    records = {lang: read_records(root / "docs" / lang) for lang in ("ko", "en")}
    head, histories = read_histories(root, data["branches"])
    stages = {s["stage"]: compare_records(s, records, histories) for s in data["stages"]}
    extra = sorted(set().union(*records.values()) - stages.keys())
    return dict(head=head, stages=stages, extra=extra)


def history_lines(result: dict):
    head = result["head"]
    checked = [row for row in result["stages"].values() if row["issues"] or row["reachability"]]
    matching = sum(not row["issues"] for row in checked)
    yield f"local HEAD {head[:12] if head else 'unknown'}  matching records {matching}/{len(checked)}"
    for label in result["extra"]:
        yield f"  {label} outside roadmap"
    for label, row in result["stages"].items():
        details = row["issues"] + [
            f"{name}:{state}" for name, state in row["reachability"].items() if state != "included"
        ]
        if details:
            yield f"  {label} history " + " ".join(details)
