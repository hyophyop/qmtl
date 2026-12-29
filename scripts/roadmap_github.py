"""Read tracker state once. Only optional first-comment links require a second read."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess

from scripts.roadmap_history import BRANCHES, REPO, URL

ROOT = Path(__file__).resolve().parents[1]

LINKS = """
query($ids:[ID!]!) {
  nodes(ids:$ids) {
    ... on PullRequestReviewThread {
      id isResolved pullRequest { number }
      comments(first:1) { nodes { url } }
    }
  }
}
"""


class ReadError(Exception):
    pass


def graphql(query, **variables):
    request = json.dumps(dict(query=query, variables=variables), separators=(",", ":")).encode()
    try:
        output = subprocess.check_output(
            ["gh", "api", "graphql", "--input", "-"],
            input=request,
            cwd=ROOT,
            stderr=subprocess.PIPE,
            timeout=60,
        )
        response = json.loads(output)
    except subprocess.CalledProcessError as error:
        if b"rate limit" in (error.stderr or b"").lower():
            raise ReadError("GitHub rate limit reached.") from error
        raise ReadError("GitHub request failed.") from error
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        raise ReadError("Cannot read GitHub response.") from error
    if not isinstance(response, dict) or response.get("errors") or not isinstance(response.get("data"), dict):
        raise ReadError("Incomplete GitHub response.")
    return response["data"]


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
          nodes { id isResolved }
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
    return graphql(query)["repository"]


def nodes(page):
    if page["pageInfo"]["hasNextPage"]:
        raise ValueError(
            "Partial result from GitHub. Inspect the full list with gh api before resuming."
        )
    return page["nodes"]


@dataclass(frozen=True)
class Review:
    pull: int
    thread: str


def pending(pull) -> tuple[Review, ...]:
    result = []
    for thread in nodes(pull["reviewThreads"]):
        thread_id, resolved = thread["id"], thread["isResolved"]
        if not isinstance(thread_id, str) or not thread_id or not isinstance(resolved, bool):
            raise ReadError("Invalid GitHub review status.")
        if not resolved:
            result.append(Review(pull["number"], thread_id))
    return tuple(result)


def pending_reviews(stages, remote):
    reviews = []
    for stage in stages:
        item = remote[stage.label]
        if not item:
            raise ReadError(f"Missing milestone {stage.number}.")
        for pull in nodes(item["pullRequests"]):
            reviews.extend(pending(pull))
    if len({r.thread for r in reviews}) != len(reviews):
        raise ReadError("Repeated GitHub review ID.")
    return reviews


def comment_links(batch, rows):
    """A detail read can supply a link, never clear or move a pending review."""
    if not isinstance(rows, list):
        return {}
    expected = {r.thread: r for r in batch}
    seen = set()
    links = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        review = expected.get(row["id"])
        if review is None:
            continue
        if review in seen:
            links.pop(review, None)
            continue
        seen.add(review)
        match row:
            case {
                "isResolved": False,
                "pullRequest": {"number": number},
                "comments": {"nodes": [{"url": str(link)}]},
            } if number == review.pull:
                if re.fullmatch(rf"{URL}/pull/{review.pull}#discussion_r[1-9][0-9]*", link):
                    links[review] = link
    return links


def review_links(reviews):
    links = {}
    for start in range(0, len(reviews), 100):
        batch = reviews[start : start + 100]
        try:
            data = graphql(LINKS, ids=[review.thread for review in batch])
        except ReadError:
            break
        links.update(comment_links(batch, data.get("nodes")))
    return links
