"""The status read decides what is unresolved. A later comment can only add a link."""

import json
from pathlib import Path
import subprocess

import pytest

from scripts import roadmap_github as github
from scripts import roadmap_status as status


ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "contracts/roadmap_reviews.json").read_bytes())
EXPECTED = CASES["expected"]


def page(*items):
    return dict(pageInfo=dict(hasNextPage=False), nodes=list(items))


def snapshot(reviews=CASES["input"]["reviews"]):
    pulls = {}
    for number, key, resolved in reviews:
        if number not in pulls:
            pulls[number] = dict(
                number=number,
                url=f"https://github.com/hyophyop/qmtl/pull/{number}",
                baseRefName="next",
                headRefName="codex/next-core",
                state="OPEN",
                reviewThreads=page(),
            )
        pulls[number]["reviewThreads"]["nodes"].append(dict(id=key, isResolved=resolved))
    stage = dict(url="stage", state="OPEN", issues=page(), pullRequests=page(*pulls.values()))
    return dict(repository=dict(M1=stage, milestones=page(), issues=page(), pullRequests=page()))


def comment(key, number, resolved, url):
    return dict(
        id=key,
        isResolved=resolved,
        pullRequest=dict(number=number),
        comments=page(dict(url=url)) if url else page(),
    )


def details():
    return dict(nodes=[comment(*row) if row else None for row in CASES["input"]["details"]])


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.setattr(status.sys, "argv", ["roadmap_status", "--json"])
    monkeypatch.setattr(status, "roadmap", lambda: [status.Stage("M1", 6, (1,))])
    monkeypatch.setattr(status, "design_coverage", lambda: {})
    monkeypatch.setattr(status, "history", lambda *_: {})

    def respond(*responses):
        requests = []

        def answer(command, *, cwd, input, stderr, timeout):
            assert command == ["gh", "api", "graphql", "--input", "-"] and cwd == ROOT
            assert stderr == subprocess.PIPE and timeout > 0
            reply = responses[len(requests)]
            requests.append(json.loads(input))
            if isinstance(reply, Exception):
                raise reply
            if isinstance(reply, bytes):
                return reply
            return json.dumps({"data": reply}).encode()

        monkeypatch.setattr(subprocess, "check_output", answer)
        return requests

    return respond


def test_only_pending_ids_are_requested_and_bound_by_pull_and_thread(cli, capsys):
    calls = cli(snapshot(), details())
    status.main()
    first, second = calls
    assert "comments(last:1)" in first["query"]
    assert "comments(first:1)" not in first["query"]
    assert second["variables"] == {"ids": EXPECTED["requested"]}
    assert "comments(first:1)" in second["query"]
    data = json.loads(capsys.readouterr().out)
    pulls = data["stages"][0]["pulls"]
    assert {
        str(pull["number"]): {k: pull[k] for k in ("unresolved", "unlinked")}
        for pull in pulls
    } == EXPECTED["pulls"]
    del data["history"]
    lines = list(status.lines(data))
    assert sum(line.startswith("  unresolved ") for line in lines) == 6
    assert sum("links unavailable" in line for line in lines) == 2


def test_no_detail_lookup_when_all_reviews_are_resolved(cli, capsys):
    calls = cli(snapshot([(101, "done", True)]))
    status.main()
    assert len(calls) == 1
    (pull,) = json.loads(capsys.readouterr().out)["stages"][0]["pulls"]
    assert not pull["unresolved"] and "unlinked" not in pull


FAILURES = [
    subprocess.CalledProcessError(1, "private", stderr=b"gh: API rate limit exceeded for private"),
    subprocess.TimeoutExpired("private", 60),
    FileNotFoundError("private"),
    b'{"data":{},"errors":[{"message":"private"}]}',
    b'{"data":null}',
    b'{"data":',
]


@pytest.mark.parametrize("failure", FAILURES)
def test_a_detail_failure_retains_every_pending_review(cli, capsys, failure):
    calls = cli(snapshot(), failure)
    status.main()
    assert len(calls) == 2
    pulls = json.loads(capsys.readouterr().out)["stages"][0]["pulls"]
    assert [[p["number"], p["unlinked"]] for p in pulls] == EXPECTED["on_detail_failure"]
    assert all(p["unresolved"] == [p["url"]] * p["unlinked"] for p in pulls)


@pytest.mark.parametrize("failure", FAILURES + [dict(repository=None), {}, snapshot([(101, "a", None)])])
def test_failed_status_does_not_print_a_report_or_echo_the_query(cli, capsys, failure):
    calls = cli(failure)
    with pytest.raises(SystemExit) as exc:
        status.main()
    expected = EXPECTED["on_status_failure"]
    assert exc.value.code == expected["exit"]
    out, message = capsys.readouterr()
    assert len(calls) == 1 and out == expected["stdout"]
    assert "--design-only" in message and "retry" in message and "private" not in message
    if isinstance(failure, subprocess.CalledProcessError):
        assert "rate limit" in message


def test_partial_review_page_does_not_start_link_lookup(cli, capsys):
    primary = snapshot()
    pulls = primary["repository"]["M1"]["pullRequests"]["nodes"]
    pulls[1]["reviewThreads"]["pageInfo"]["hasNextPage"] = True
    calls = cli(primary)
    with pytest.raises(SystemExit):
        status.main()
    assert "Partial result" in capsys.readouterr().err
    assert len(calls) == 1


def test_detail_batches_are_limited_and_do_not_retry_after_a_failure(cli, capsys):
    rows = [(101 + i // 100, f"R{i}", False) for i in range(201)]
    first = [
        comment(key, n, False, f"https://github.com/hyophyop/qmtl/pull/{n}#discussion_r{i}")
        for i, (n, key, _) in enumerate(rows[:100], 1)
    ]
    calls = cli(snapshot(rows), dict(nodes=first), FileNotFoundError())
    status.main()
    _, one, two = calls
    assert one["variables"]["ids"] == [key for _, key, _ in rows[:100]]
    assert two["variables"]["ids"] == [key for _, key, _ in rows[100:200]]
    pulls = json.loads(capsys.readouterr().out)["stages"][0]["pulls"]
    assert [len(p["unresolved"]) for p in pulls] == [100, 100, 1]
    assert [p.get("unlinked", 0) for p in pulls] == [0, 100, 1]


def test_ambiguous_or_untrusted_links_cannot_be_attached_to_another_review():
    review = github.Review(101, "first")
    valid = EXPECTED["pulls"]["101"]["unresolved"][0]
    row = comment("first", 101, False, valid)
    assert github.comment_links([review], [row]) == {review: valid}
    for response in [
        None,
        [row, row],
        [dict(row, id="other")],
        [dict(row, comments=None)],
        [comment("first", 101, False, valid.replace("/101", "/999"))],
        [comment("first", 101, False, valid.replace("github.com", "elsewhere.invalid"))],
        [comment("first", 101, False, valid + "\x1b")],
    ]:
        assert not github.comment_links([review], response)


@pytest.mark.parametrize("kind", ["duplicate", "url", "page", "issues"])
def test_ambiguous_status_never_triggers_a_follow_up_lookup(cli, kind):
    primary = snapshot()
    repo = primary["repository"]
    first, second = repo["M1"]["pullRequests"]["nodes"]
    if kind == "duplicate":
        second["reviewThreads"]["nodes"][0]["id"] = "first"
    if kind == "url":
        second["url"] = first["url"]
    if kind == "page":
        repo["milestones"]["pageInfo"]["hasNextPage"] = None
    if kind == "issues":
        repo["issues"]["pageInfo"]["hasNextPage"] = True
    calls = cli(primary)
    with pytest.raises(SystemExit):
        status.main()
    assert len(calls) == 1


def test_an_id_is_passed_as_data_and_the_next_run_can_recover(cli, capsys):
    key = 'quote"\\newline\n{opaque}'
    primary = snapshot([(101, key, False)])
    url = EXPECTED["pulls"]["101"]["unresolved"][0]
    calls = cli(primary, FileNotFoundError(), primary, dict(nodes=[comment(key, 101, False, url)]))
    status.main()
    assert "unlinked" in capsys.readouterr().out
    status.main()
    (pull,) = json.loads(capsys.readouterr().out)["stages"][0]["pulls"]
    assert pull["unresolved"] == [url] and "unlinked" not in pull
    assert calls[1] == calls[3] == dict(query=github.LINKS, variables=dict(ids=[key]))


def test_completed_issues_are_still_checked_for_pending_work():
    row = dict(number=1, state="CLOSED", stateReason="COMPLETED", url="issue", comments=page())
    for body, pending in [
        ("- [x] done", []),
        ("inline - [ ] not a task", []),
        ("closed\n- [ ] one\n- [x] two\n- [ ] 세 번째", ["one", "세 번째"]),
        ("- [ ] ", []),
    ]:
        assert status.issue_progress(dict(row, body=body))["unchecked"] == pending
