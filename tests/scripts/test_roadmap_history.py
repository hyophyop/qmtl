"""Milestone history is evidence per checkout, independent of CI and issue closure."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from scripts import roadmap_history as records
from scripts import roadmap_status as status


ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "contracts/roadmap_history.json").read_bytes())
EXAMPLES = CASES["input"]
OID = {label: sha for label, _, _, sha in EXAMPLES["stages"]}
TIPS = ("HEAD", "next", "codex/next-core")


def pull(number, commit):
    return dict(number=number, merge=commit, state="MERGED", head=TIPS[2], base=TIPS[1])


def row(label="M1", number=101, commit_from="M1", path="cases.md"):
    root = f"https://github.com/{status.REPO}"
    sha = OID[commit_from]
    return (
        f"| {label} | [#{number}]({root}/pull/{number}) | "
        f"[{sha[:8]}]({root}/commit/{sha}) | [Report]({path}) |"
    )


def write_table(locale, lines):
    base = locale / "verification"
    base.mkdir(parents=True)
    for name in EXAMPLES["present"]:
        (base / name).parent.mkdir(exist_ok=True)
        (base / name).touch()
    (base / "progress.md").write_text("\n".join(lines) + "\n")


def test_independent_milestones_and_missing_history(tmp_path):
    tables = {}
    for lang in ("ko", "en"):
        locale = tmp_path / lang
        write_table(locale, [row(*args) for args in EXAMPLES[lang]])
        tables[lang] = records.read_records(locale)
    graphs = {
        tip: records.UNAVAILABLE
        if labels is None
        else records.History(frozenset(OID[m] for m in labels), True)
        for tip, labels in EXAMPLES["included"].items()
    }
    actual = {}
    for label, state, number, sha in EXAMPLES["stages"]:
        stage = dict(stage=label, state=state, pulls=[pull(number, sha)] if number else [])
        actual[label] = records.compare_records(stage, tables, graphs)
    want = CASES["expected"]
    assert {m: r["issues"] for m, r in actual.items()} == want["records"]
    assert {
        m: [r["reachability"][tip] for tip in TIPS] for m, r in actual.items() if r["reachability"]
    } == want["reachability"]
    rendered = "\n".join(records.history_lines(dict(head=OID["M1"], stages=actual, extra=[])))
    assert "M2 history ko:missing en:missing HEAD:absent" in rendered
    assert "M1 history codex/next-core:unknown" in rendered
    assert "M8 history record_pending" in rendered and "M7 history" not in rendered


@pytest.mark.parametrize(
    "old,new",
    [
        ("#101", "#100"),
        ("11111111]", "11111112]"),
        ("/commit/", "/pull/"),
        ("github.com", "githubXcom"),
        ("hyophyop/qmtl", "hyophyop/other"),
        ("/pull/101", "/pull/110"),
    ],
)
def test_hidden_and_visible_link_identity_must_agree(tmp_path, old, new):
    write_table(tmp_path, [row().replace(old, new)])
    assert records.read_records(tmp_path) == {"M1": "invalid"}


def test_one_locale_cannot_borrow_the_other_locales_report(tmp_path):
    write_table(tmp_path / "ko", [row(path="../../en/verification/cases.md")])
    write_table(tmp_path / "en", [row()])
    assert records.read_records(tmp_path / "ko") == {"M1": "document"}


def test_unmerged_or_wrong_branch_and_other_prs_do_not_forge_integration():
    tables = {"ko": {"M1": records.Record(101, OID["M1"], "one.md")}}
    merged = pull(101, OID["M1"])
    stage = dict(stage="M1", state="CLOSED")
    for change in ({"state": "OPEN"}, {"base": "main"}, {"head": "topic"}):
        wrong = dict(stage, pulls=[dict(merged, **change)])
        assert records.compare_records(wrong, tables, {})["issues"] == ["missing_merge"]
    several = dict(stage, pulls=[merged, pull(102, OID["M2"])])
    assert records.compare_records(several, tables, {})["issues"] == []
    assert records.compare_records(several, {}, {})["issues"] == ["ambiguous_merge"]


def test_archive_still_checks_files_and_reports_extra_rows(tmp_path, monkeypatch):
    def unexpected(*args):
        pytest.fail(f"Git called in archive: {args}")

    monkeypatch.setattr(records, "_git", unexpected)
    write_table(tmp_path / "docs/ko", [row(), row("M9")])
    stage = dict(stage="M1", state="CLOSED", pulls=[pull(101, OID["M1"])])
    result = records.history(tmp_path, dict(stages=[stage], branches={"next": None}))
    assert result["head"] is None and result["extra"] == ["M9"]
    assert result["stages"]["M1"] == {
        "issues": ["en:missing"],
        "reachability": {"HEAD": "unknown", "next": "unknown"},
    }


def git(root, *args):
    return subprocess.check_output(
        [
            "git",
            "-c",
            "user.name=QMTL",
            "-c",
            "user.email=qmtl@example.invalid",
            "-c",
            "commit.gpgSign=false",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        cwd=root,
        text=True,
    ).strip()


def test_local_tip_remote_tips_and_shallow_boundary(tmp_path):
    root = tmp_path / "full"
    root.mkdir()
    git(root, "init", "-q", "-b", "next")
    git(root, "commit", "--allow-empty", "-qm", "first")
    first = git(root, "rev-parse", "HEAD")
    git(root, "commit", "--allow-empty", "-qm", "second")
    second = git(root, "rev-parse", "HEAD")
    shallow = tmp_path / "shallow"
    git(root, "clone", "--depth=1", "-q", root.as_uri(), str(shallow))
    tips = {"next": {"oid": second}, "codex/next-core": {"oid": first}}
    git(root, "checkout", "-q", "--detach", first)
    (root / "local.md").write_text("keep")
    before = git(root, "status", "--porcelain")
    here, full = records.read_histories(root, tips, frozenset({first, second}))
    assert here == first
    assert [full[t].contains(second) for t in TIPS] == ["absent", "included", "absent"]
    assert full["HEAD"].contains(first) == "included"
    assert git(root, "rev-parse", "HEAD") == first
    assert git(root, "status", "--porcelain") == before
    here, limited = records.read_histories(shallow, tips, frozenset({first, second}))
    assert here == second
    assert limited["HEAD"].contains(second) == "included"
    assert [limited[t].contains(first) for t in TIPS] == ["unknown"] * 3
    assert git(shallow, "rev-list", "HEAD") == second


def test_roadmap_query_runs_once_and_never_for_design_only(monkeypatch, capsys):
    calls = []
    data = dict(stages=[], branches={}, unlisted=[])
    monkeypatch.setattr(status, "fetch", lambda _: calls.append("github") or {})
    monkeypatch.setattr(status, "snapshot", lambda *_: data)
    monkeypatch.setattr(status, "report", lambda *_: data)
    monkeypatch.setattr(
        status,
        "history",
        lambda *_: calls.append("history") or dict(head=OID["M2"], stages={}, extra=[]),
    )
    monkeypatch.setattr(status, "design_coverage", lambda: {"partial": ["ID"]})
    monkeypatch.setattr(status.sys, "argv", ["roadmap_status", "--json"])
    status.main()
    body = json.loads(capsys.readouterr().out)
    assert calls == ["github", "history"]
    assert body["history"]["head"] == OID["M2"] and body["design"] == {"partial": ["ID"]}
    calls.clear()
    monkeypatch.setattr(status.sys, "argv", ["roadmap_status", "--json", "--design-only"])
    status.main()
    assert json.loads(capsys.readouterr().out) == {"design": body["design"]}
    assert calls == []


def test_both_checked_in_tables_resolve_to_the_same_reports():
    ko, en = (records.read_records(ROOT / "docs" / language) for language in ("ko", "en"))
    assert ko and ko == en
    assert all(isinstance(entry, records.Record) for entry in ko.values())
    assert ko.keys() <= {s.label for s in status.roadmap()}


def test_quick_start_verifies_retained_results_before_optional_source_comparison():
    def blocks(file):
        return [chunk.split("```")[0] for chunk in file.read_text().split("```sh\n")[1:]]

    readme = blocks(ROOT / "README.md")[0]
    ko, en = (
        blocks(ROOT / "docs" / language / "verification/product.md") for language in ("ko", "en")
    )
    assert ko[:2] == en[:2]
    for instructions in (readme, ko[0]):
        assert "scripts.verify_product --summary" in instructions
        assert "--compare-source" not in instructions
    assert "scripts.verify_product --compare-source" in ko[1]


def test_record_on_a_merged_branch_and_later_sibling_tip(tmp_path):
    git(tmp_path, "init", "-q", "-b", "next")
    git(tmp_path, "commit", "--allow-empty", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "side")
    git(tmp_path, "commit", "--allow-empty", "-qm", "side")
    side = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "checkout", "-q", "next")
    git(tmp_path, "commit", "--allow-empty", "-qm", "other")
    other = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "merge", "-q", "--no-ff", "side", "-m", "merge")
    head = git(tmp_path, "rev-parse", "HEAD")
    tips = {"next": {"oid": other}, "codex/next-core": {"oid": side}}
    here, refs = records.read_histories(tmp_path, tips, frozenset({side, other, head}))
    assert here == head
    assert [refs[t].contains(side) for t in TIPS] == ["included", "absent", "included"]
    assert [refs[t].contains(other) for t in TIPS] == ["included", "included", "absent"]
    assert [refs[t].contains(head) for t in TIPS] == ["included", "absent", "absent"]


def test_missing_or_invalid_object_does_not_turn_into_a_git_option(tmp_path):
    git(tmp_path, "init", "-q", "-b", "next")
    git(tmp_path, "commit", "--allow-empty", "-qm", "local")
    commit = git(tmp_path, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="Invalid merge"):
        records.read_histories(tmp_path, {}, frozenset(["--all"]))
    tips = {"next": {"oid": "--all"}, "codex/next-core": {"oid": OID["M2"]}}
    _, refs = records.read_histories(tmp_path, tips, frozenset({commit, OID["M1"]}))
    assert refs["HEAD"].contains(OID["M1"]) == "absent"
    assert refs["HEAD"].contains(commit) == "included"
    assert refs["next"].contains(commit) == "unknown"
    assert refs["codex/next-core"].contains(commit) == "unknown"


def test_unreadable_links_do_not_hide_other_milestones(tmp_path):
    same = tmp_path / "verification/cases.md"
    loop = tmp_path / "verification/loop.md"
    write_table(
        tmp_path,
        [
            row(path=str(same)),
            row("M2", path="loop.md"),
            row("M3", path="a" * 1500 + ".md"),
            row("M4").replace("101", "1" * 5000),
            row("M5"),
        ],
    )
    loop.symlink_to(loop.name)
    assert records.read_records(tmp_path) == {
        "M1": "document",
        "M2": "document",
        "M3": "document",
        "M4": "invalid",
        "M5": records.Record(101, OID["M1"], "cases.md"),
    }


def test_identical_tips_share_a_single_query(monkeypatch, tmp_path):
    (tmp_path / ".git").touch()
    calls = []

    def git_read(root, *args):
        calls.append(args)
        return ["false", OID["M2"]] if args[0] == "rev-parse" else []

    monkeypatch.setattr(records, "_git", git_read)
    tips = {tip: {"oid": OID["M2"]} for tip in TIPS[1:]}
    _, refs = records.read_histories(tmp_path, tips, frozenset({OID["M1"], OID["M2"]}))
    assert len(calls) == 2
    assert all(refs[t].contains(OID["M1"]) == "included" for t in TIPS)
    assert all(refs[t].contains(OID["M2"]) == "included" for t in TIPS)


def test_merged_pull_without_commit_is_not_a_pending_implementation():
    stage = dict(stage="M2", state="OPEN", pulls=[pull(102, None)])
    assert records.compare_records(stage, {}, {}) == dict(issues=["missing_merge"], reachability={})

def test_report_includes_remote_stages_even_when_their_issues_have_closed():
    catalog = EXAMPLES["catalog"]
    stages = [status.Stage(label, number, (number,)) for label, number in catalog["assigned"]]
    empty = dict(pageInfo=dict(hasNextPage=False), nodes=[])
    overview = dict(
        issues=empty,
        pullRequests=empty,
        milestones=dict(
            empty,
            nodes=[
                dict(number=number, title=title, state=state)
                for number, state, title in catalog["remote"]
            ],
        ),
    )
    for s in stages:
        overview[s.label] = dict(state="CLOSED", url=s.label, issues=empty, pullRequests=empty)
    result = status.report(status.snapshot(stages, overview), {})
    assert result["unlisted"] == []
    assert result["outside"] == CASES["expected"]["outside"]
    display = list(status.lines(result))
    for record in result["outside"]:
        assert (
            f"{record['stage']} {record['state']} outside local roadmap "
            f"https://github.com/{status.REPO}/milestone/{record['number']}" in display
        )
    overview["milestones"]["pageInfo"] = dict(hasNextPage=True)
    with pytest.raises(ValueError, match="Partial result"):
        status.snapshot(stages, overview)


def test_one_query_covers_all_stages_and_milestone_states(monkeypatch):
    calls = []

    def answer(command, cwd, input, **kwargs):
        calls.append(json.loads(input)["query"])
        assert cwd == ROOT
        return b'{"data":{"repository":{"example":1}}}'

    monkeypatch.setattr(subprocess, "check_output", answer)
    stages = status.roadmap()
    assert status.fetch(stages) == {"example": 1}
    (query,) = calls
    assert "milestones(first:100,states:[OPEN,CLOSED])" in query
    assert query.count("reviewThreads(") == 1
    for stage in stages:
        assert f"{stage.label}:milestone(number:{stage.number})" in query
