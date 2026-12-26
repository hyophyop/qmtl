"""Recover work from the roadmap and the live tracker independently of chat history."""

import pytest

from scripts.roadmap_status import REPO, Stage, assignments, lines, nodes, report, roadmap


def test_both_maps_assign_issues_once_and_distinguish_dependencies():
    stages = roadmap()
    owners = {n: stage.label for stage in stages for n in stage.issues}
    assert owners[2124] == "M5"  # work starts at M1
    assert owners[2110] == "M4"  # used in several other stages
    expected = (2131, 2137, 2139, 2140, 2141, 2142, 2143, 2144, 2145, 2146, 2147, 2148, 2149)
    assert tuple(sorted(key for key, owner in owners.items() if owner == "M7")) == expected
    assert all(k in {s.label for s in stages} for k in ("M1", "M2", "M3", "M4", "M5", "M6", "M7"))


def test_repeated_issue_assignment_and_partial_pages_do_not_report_completion():
    root = f"https://github.com/{REPO}"
    stage = f"## M1\n\n[first]({root}/milestone/6) [a]({root}/issues/2100)\n"
    with pytest.raises(ValueError):
        assignments(stage + stage.replace("M1", "M2").replace("milestone/6", "milestone/7"))
    with pytest.raises(ValueError):
        nodes({"pageInfo": {"hasNextPage": True}, "nodes": []})


def page(*items):
    return dict(pageInfo=dict(hasNextPage=False), nodes=list(items))


def test_a_merged_pr_and_closed_milestone_can_still_have_work():
    issue = dict(
        number=1,
        body="- [x] done\n- [ ] verify\x1b\n",
        state="CLOSED",
        stateReason="COMPLETED",
        url="issue",
        comments=page(dict(url="evidence")),
    )
    merged = dict(
        number=3,
        state="MERGED",
        headRefName="codex/next-core",
        baseRefName="next",
        mergeCommit=dict(oid="a" * 40),
        url="integration",
        reviewThreads=page(
            dict(isResolved=False, comments=page(dict(url="thread"))),
            dict(isResolved=True, comments=page(dict(url="done"))),
        ),
    )
    stage = dict(
        state="CLOSED",
        url="stage",
        issues=page(issue, dict(issue, number=4)),
        pullRequests=page(merged),
    )
    data = report(
        [Stage("M1", 6, (1, 2))],
        dict(
            M1=stage,
            issues=page(dict(number=5, url="more")),
            pullRequests=page(),
            baseline={"target": dict(oid="a" * 40, statusCheckRollup=None)},
        ),
    )
    assert data["unlisted"] == ["more"]
    assert data["stages"][0]["missing"] == [2] and data["stages"][0]["added"] == [4]
    rendered = "\n".join(lines(data))
    for text in [
        "checks=unknown",
        "codex/next-core missing",
        "evidence",
        "unresolved thread",
        "[ ] verify",
        "more",
    ]:
        assert text in rendered
    assert "done" not in rendered and "\x1b" not in rendered
