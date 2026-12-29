"""Reconcile local integration records with a single read of the GitHub tracker."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess

REPO = "hyophyop/qmtl"
URL = re.escape(f"https://github.com/{REPO}")
BRANCHES = {"baseline": "next", "development": "codex/next-core"}
OID = re.compile("[0-9a-f]{40}")
_STAGE = re.compile(r"^\|\s*(M[1-9][0-9]*)\s*\|")
_LINKS = re.compile(
    rf"\s*\[#([1-9][0-9]{{0,9}})\]\({URL}/pull/\1\)\s*\|"
    rf"\s*\[([0-9a-f]{{7,40}})\]\({URL}/commit/([0-9a-f]{{40}})\)\s*\|"
    r"\s*\[[^]]+\]\(([\w./-]+\.md)\)\s*\|\s*"
)


@dataclass(frozen=True)
class Record:
    number: int
    merge: str
    document: str


def _record(line: str, start: int, locale: Path) -> Record | str:
    links = _LINKS.fullmatch(line, start)
    if not links or not links[3].startswith(links[2]):
        return "invalid"
    relative = Path(links[4])
    if relative.is_absolute():
        return "document"
    try:
        path = (locale / "verification" / relative).resolve(strict=True)
        if not path.is_relative_to(locale) or not path.is_file():
            return "document"
    except (OSError, RuntimeError):  # Includes broken links and symlink cycles.
        return "document"
    return Record(int(links[1]), links[3], links[4])


def read_records(locale: Path) -> dict[str, Record | str]:
    """Each locale owns its verification pages, including links to sibling contracts."""
    file = locale / "verification/progress.md"
    if not file.is_file():
        return {}
    locale = locale.resolve()
    rows = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        stage = _STAGE.match(line)
        if not stage:
            continue
        label = stage[1]
        rows[label] = "duplicate" if label in rows else _record(line, stage.end(), locale)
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


def _git(root: Path, *args: str) -> list[str] | None:
    result = subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", *args],
        cwd=root,
        capture_output=True,
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),
    )
    if result.returncode:
        return None
    return result.stdout.decode("ascii").splitlines()


def _reachable(root: Path, tip: str, requested: frozenset[str], complete: bool) -> History:
    # Every requested merge is a positive root. Subtracting a tip removes exactly
    # its ancestors, including merges reached through non-first parents.
    outside = _git(root, "rev-list", *sorted(requested), "--not", tip)
    if outside is not None:
        return History(requested.difference(outside), complete)
    # A missing requested object (e.g. a shallow clone) can invalidate the set query.
    visible = _git(root, "rev-list", tip)
    return History(requested.intersection(visible), complete) if visible else UNAVAILABLE


def read_histories(
    root: Path, branches: dict, requested: frozenset[str]
) -> tuple[str | None, dict[str, History]]:
    """Check only the reported tips, even if local tracking refs are stale."""
    if not all(OID.fullmatch(sha) for sha in requested):
        raise ValueError("Invalid merge commit ID")
    repo = (root / ".git").exists()
    state = _git(root, "rev-parse", "--is-shallow-repository", "HEAD") if repo else None
    shallow, head = state if state and len(state) == 2 else ("true", None)
    tips = {"HEAD": head, **{name: branch and branch["oid"] for name, branch in branches.items()}}
    available = {oid for oid in tips.values() if oid and OID.fullmatch(oid)}

    def check(oid):
        return oid, _reachable(root, oid, requested, shallow == "false")

    if not head or not requested:
        return head, dict.fromkeys(tips, UNAVAILABLE)
    if len(available) == 1:
        histories = dict(map(check, available))
    else:
        with ThreadPoolExecutor(max_workers=3) as workers:
            histories = dict(workers.map(check, available))
    return head, {name: histories.get(oid, UNAVAILABLE) for name, oid in tips.items()}


def _differences(entries, number: int, merge: str) -> list[str]:
    problems = []
    documents = set()
    for lang, entry in entries.items():
        if not isinstance(entry, Record):
            problems.append(f"{lang}:{entry or 'missing'}")
            continue
        if entry.number != number:
            problems.append(f"{lang}:pr")
        if entry.merge != merge:
            problems.append(f"{lang}:commit")
        documents.add(entry.document)
    if len(documents) > 1:
        problems.append("different_documents")
    return problems


def _integrations(stage: dict) -> dict[int, str | None]:
    return {
        pr["number"]: pr["merge"]
        for pr in stage["pulls"]
        if pr["state"] == "MERGED"
        and pr["base"] == BRANCHES["baseline"]
        and pr["head"] == BRANCHES["development"]
    }


def compare_records(stage: dict, records: dict, histories: dict[str, History]) -> dict:
    entries = {lang: rows.get(stage["stage"]) for lang, rows in records.items()}
    merged = _integrations(stage)
    closed = stage["state"] == "CLOSED"
    if not merged:
        missing = closed or any(entries.values())
        return dict(issues=["missing_merge"] if missing else [], reachability={})

    # When a milestone has several PRs, the table identifies the integration PR.
    candidates = merged.keys()
    if len(merged) > 1:
        candidates = candidates & {r.number for r in entries.values() if isinstance(r, Record)}
    if len(candidates) != 1:
        return dict(issues=["ambiguous_merge"], reachability={})
    (number,) = candidates
    merge = merged[number]
    if not merge:
        return dict(issues=["missing_merge"], reachability={})
    issues = (
        ["record_pending"]
        if not closed and not any(entries.values())
        else _differences(entries, number, merge)
    )
    reachability = {name: graph.contains(merge) for name, graph in histories.items()}
    return dict(issues=issues, reachability=reachability)


def history(root: Path, data: dict) -> dict:
    records = {lang: read_records(root / "docs" / lang) for lang in ("ko", "en")}
    requested = frozenset(sha for s in data["stages"] for sha in _integrations(s).values() if sha)
    head, histories = read_histories(root, data["branches"], requested)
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
