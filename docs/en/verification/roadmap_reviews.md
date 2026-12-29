# Roadmap query costs and recovery of unresolved reviews

In the [resume command](progress.md), `unresolved` lists outstanding reviews **as of the status read**. Check it alongside [integration history](roadmap_history.md). Inspect outstanding reviews even on PRs assigned to a closed milestone.

## Where to look

In the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_reviews.json), the first of two pending reviews on PR 101 links to its first comment. The second was resolved during the follow-up. Both entries remain in the original order, with the PR URL for the second and `unlinked` equal to 1. On PR 102, one of the four entries points to another PR and two lack readable details, so `unlinked` is 3. Repeated URLs still count separately.

- A remaining page in any list of issues, PRs, reviews or milestones prevents a report. If the command flags a partial list, inspect the remaining pages with `gh api`.
- Check access and connectivity. If rate limited, use `gh api graphql -f query='query{rateLimit{remaining resetAt}}'` to check the remaining points and reset time. Rerun the resume command after recovery. Meanwhile, `uv run --locked python -m scripts.roadmap_status --design-only` checks local design without GitHub.
- Request comment links for unresolved reviews in batches of at most 100. A failed read stops further requests. Keep links already verified and use the original PR for remaining entries. Links cannot change the initial status. The next run starts with a fresh read.

## GitHub reads

On 29 December 2026 UTC we compared 42 stages and 92 issues. All 16 reviews in the first two responses were resolved. The state matched after excluding the different review fields (first comment or thread ID) and query cost information. Both requests included the latest comment for each issue. The third request would normally be skipped here. We sent it separately for the same 16 IDs to check the links.

| Request | GitHub points | Query B | Request JSON B | Response B | Elapsed ms |
| --- | --- | --- | --- | --- | --- |
| First comment on every review | 891 | 2,501 | 2,543 | 298,428 | 2,582.278 |
| Review ID and resolution state | 51 | 2,468 | 2,510 | 297,306 | 2,182.611 |
| Separate link comparison | 1 | 223 | 651 | 2,965 | 662.523 |

Cost is the `rateLimit.cost` in each response. We timed each request once from starting `gh api graphql --input -` through receiving stdout. Request and response sizes count bytes on stdin and stdout. They exclude transport compression, headers and authentication. Without the cost fields the two status queries are 2,456 B and 2,423 B. These results do not establish typical response time or network traffic. Outstanding reviews add another wait and response.

We replayed `gh` responses in a fresh Python environment with an archive lacking Git history. We marked all 16 reviews as unresolved in a local copy of the first response. Both a subsequent response showing all as resolved and a connection failure preserved 16 PR links. With the details restored as unresolved in reverse order, all 16 first-comment links matched the original query. A simulated rate limit on the status read returned exit code 1 with 0 B on stdout. The local design check sent no requests.

## Local processing time

The [comparison files](https://github.com/hyophyop/qmtl/tree/next/verification/m42-roadmap-reviews) include `transactions.json` with the three revisions, request sizes and fingerprints. A is the baseline. B looks up comments only for unresolved reviews. C parses the state once and skips the regular expression when the issue lacks an unchecked marker. Closed issues are also checked for pending work. Issue bodies and credentials are excluded from the repository.

Other checks were running on macOS 26.5.2 arm64 with Python 3.11.18. We used fixed responses for each query, timing JSON parsing, stage evaluation, text and JSON generation and writing and flushing a temporary log. We excluded GitHub waits, Git history and local design checks. The table shows the initial order of each round. After 12 warm-ups, we alternated the order and its reverse for 1,024 comparisons per round. All outputs matched byte for byte at 8,677 B of text and 46,672 B of JSON.

| A → C | p50 ms | p95 ms | p99 ms | max ms | Σ ms |
| --- | --- | --- | --- | --- | --- |
| A, B, C | 2.505 → 2.105 | 3.484 → 2.986 | 6.074 → 5.544 | 8.838 → 8.441 | 2,739.326 → 2,305.909 |
| C, B, A | 2.482 → 2.065 | 2.824 → 2.412 | 4.833 → 4.386 | 12.941 → 6.609 | 2,646.074 → 2,206.508 |

`timings.jsonl` also retains two rounds per preliminary change. With 256 comparisons per round, separating status parsing in `snapshot` added 0.071 and 0.082 ms to the medians. Checking for the marker first in `marker` lowered the medians but p99 rose from 6.786 to 7.501 ms and from 6.204 to 11.065 ms. Both rounds of `validated` in the table had lower p99. These measurements do not bound performance under different loads. Raw times are in ns and `current` is the candidate at each step.

## Recheck

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and run from the repository root. This checks the independent cases without GitHub and computes the median, nearest-rank p95 and p99, maximum and total in ms from retained samples.

```sh
(
  set -eu
  export UV_PYTHON=3.11
  uv run --locked python -m pytest -q -p no:cacheprovider -W error \
    tests/scripts/test_roadmap_status.py tests/scripts/test_roadmap_history.py \
    tests/scripts/test_roadmap_reviews.py
  uv run --locked python - <<'PY'
from pathlib import Path
from statistics import median
import json, math

root = Path("verification/m42-roadmap-reviews")
a, b, links = json.loads((root / "transactions.json").read_text())["requests"]
print("points", a["cost"], b["cost"], links["cost"])
print("response difference", a["response_stdout"] - b["response_stdout"])
trials = [json.loads(line) for line in (root / "timings.jsonl").read_text().splitlines()]
assert len(trials) == 6 and len({row["sha256"] for row in trials}) == 1
for row in trials:
    for key, values in row["samples_ns"].items():
        n = len(values)
        assert row["pairs"] == n and min(values) > 0
        times = sorted(values)
        p95, p99 = (times[math.ceil(n * q) - 1] for q in (.95, .99))
        metrics = (median(times), p95, p99, max(times), sum(times))
        print(row["trial"], row["reverse"], key, *(round(t / 1e6, 3) for t in metrics))
PY
)
```
