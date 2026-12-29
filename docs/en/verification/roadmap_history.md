# Checking integration history when resuming work

Use the [resume command](progress.md) to compare evidence in the current worktree with each milestone's integration PR on GitHub. Fetch both branches in a new checkout. Preserve any local edits and use a separate worktree to check a verified commit.

See [outstanding reviews and query recovery](roadmap_reviews.md) for the status and link read times, their costs and recovery checks.

## Reading the result

`matching records` counts stages where both languages link to the integration PR and merge commit and have evidence files at matching relative paths. Check the evidence for each stage to assess document contents and execution results. A matching record may still have a Git history warning.

This was the first discrepancy in a [worktree just before M35 integration](https://github.com/hyophyop/qmtl/commit/bc50b0e3a7c606d1494c0fa73a123dd6d4be63b6) with the GitHub state after M37.

```text
local HEAD bc50b0e3a7c6  matching records 34/37
  M35 history ko:missing en:missing HEAD:absent
```

Both tables lack M35 and the checkout lacks the merge. M36 and M37 had the same discrepancies. Immediately after the M36 merge at `3b3daeb7`, M36 only lacked both table entries. All 37 records matched at `8b17dfc8`. M38 through M40 were awaiting integration at query time.

| Indicator | What to check |
| --- | --- |
| `ko:pr`, `en:commit`, `invalid` | Compare the PR with the milestone, including the visible number, link target and short commit ID. |
| `missing`, `duplicate`, `document`, `different_documents` | Check the rows and evidence paths in both languages. |
| `record_pending`, `missing_merge`, `ambiguous_merge` | Inspect stage state, integration PRs and whether a post-merge record is available. |
| `absent`, `unknown` | Distinguish absence in a complete history from insufficient evidence. Fetch both branches and retry when tips are unavailable. |

In `--json`, `history.stages.M35` gives record differences under `issues` and ancestry per tip under `reachability`. The top-level `stages` holds GitHub issues and PRs for each milestone. `history.extra` lists records outside the roadmap. The full query needs GitHub access. `--design-only` checks the local design and its references.

## Error detection and recovery

We checked [nine independent stages](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_history.json) and used separate Git repositories to test side branches, shallow history, identical tips and unavailable tips. Following only first parents missed the M5 integration. The check follows all parents and reports absence only with complete history. A source archive without Git still matched 37 records, leaving all 111 checks across three tips unknown.

The [M7 checks](product.md) distinguish recalculating retained evidence from comparing the sources measured at installation. All 259 source paths matched at `fc497900`. At `0e00c66f` the comparison identified 329 added, missing or changed paths. Recalculating the retained results produced identical output in an archive and a checkout. Source comparison will not use ignore rules from another repository containing the archive.

## Cost of repeated queries

`8e5134d7` read the full history for each tip. `e3f86aba` reads commits reachable from the target merges after subtracting each tip's ancestry. Identical tips share one read. Distinct tips run concurrently, up to three at a time. If objects are missing, the check falls back to the history visible from that tip.

We ran the checks alongside M38 local verification on an Apple M1 Max with macOS 26.5.2, Python 3.11.18 and Apple Git 2.50.1. The one-minute load averages at the ends of the rounds were 12.2, 17.4, 18.7 and 23.6. Each round alternated order for 128 pairs after one warmup pair. A is the initial implementation, B the revision. Arrows show A to B. The first column identifies the checkout and the second gives the implementation that ran first after warmup.

Timing includes reading both documents, Git queries, rendering history in text and JSON, counting bytes and flushing writes to a temporary log. The p50 is the median, p95 and p99 use nearest rank, and the total sums the 128 elapsed times per implementation. The GitHub request was outside the timed section. Other processes ran concurrently.

| Checkout | First | p50 ms | p95 ms | p99 ms | Max ms | Total s |
| --- | --- | --- | --- | --- | --- | --- |
| `8b17dfc8` | A | 64.628 → 40.575 | 86.903 → 53.956 | 104.706 → 74.334 | 240.325 → 102.180 | 8.780 → 5.451 |
| `bc50b0e3` | A | 118.999 → 62.029 | 189.287 → 94.883 | 234.982 → 106.294 | 243.490 → 116.272 | 15.945 → 8.098 |
| `bc50b0e3` | B | 131.086 → 70.771 | 186.889 → 96.164 | 213.320 → 112.069 | 277.947 → 124.961 | 17.580 → 9.275 |
| `8b17dfc8` | B | 101.074 → 66.109 | 141.355 → 93.020 | 185.393 → 275.265 | 337.866 → 294.487 | 13.763 → 9.277 |

The median and total fell in all four rounds. The last p99 rose by 89.872 ms. Git stdout fell from 297,461 to 47 B on the matching checkout (three calls) and from 444,815 to 1,154 B on the older one (four calls). Both implementations produced byte-identical history output in all 512 pairs.

With a 40-stage roadmap at the time, the command sent one 20,074 B GraphQL query, unchanged from before history reporting. For the same tracker data, including history increased total text output from 9,215 to 9,263 B and JSON from 47,420 to 54,478 B. Git stdout measures local interprocess data. We draw no conclusions about network traffic, GitHub response time or trading latency.

## When the roadmap itself is out of date

We checked the two M13 roadmaps while waiting for M39 integration. The earlier query found four open issues and PRs outside that roadmap. M14 through M38 were all closed and absent from that list. Comparing [stage labels and numbers](progress.md) identified 28 missing stages, 25 of them closed. A title change after the label leaves the assignment unchanged if its number and label still match.

If a stage appears under `outside local roadmap` or JSON `outside`, preserve working files and rerun the check on the latest `next`. Here `CLOSED` describes the GitHub milestone. Use a roadmap covering that stage to inspect ancestry and outstanding reviews. One query reads up to 100 milestones. It stops if another page remains because partial results cannot establish completion.

### Query size and processing costs

A single GraphQL fragment now defines the detail fields for 41 milestones. The query body shrank from 20,565 to 2,422 B. Including the list of states, titles and numbers increased the compact UTF-8 JSON representation of the repository response from 290,081 to 294,304 B. This compares one response with and without the list. With all stages assigned, text excluding history stayed at 9,414 B and JSON increased from 46,580 to 46,597 B.

On the same machine, two rounds reversed starting order and compared 512 pairs each after 12 warmup pairs. Timing includes JSON decoding, evaluating the stages, rendering text and JSON, writing the log and flushing it. It excludes Git and network waits. In `catalog.jsonl`, time is in ns, sizes are in bytes and arrays give values before and after adding the list. The additional check cost time in both rounds.

| Round | p50 ms | p99 ms | Total ms |
| --- | ---: | ---: | ---: |
| 1 | 2.443 → 2.497 | 4.827 → 4.712 | 1,283.508 → 1,304.105 |
| 2 | 2.410 → 2.454 | 3.824 → 4.510 | 1,263.148 → 1,345.622 |

### Checking older roadmaps

This command reads the retained `milestones.json` and seven historical roadmaps. It prints the commit, count of unassigned stages and count of closed stages among them. The first line is `7fb35944 28 25` and the last is `c873700b 0 0`.

```sh
uv run --locked python - <<'PY'
import json
import subprocess
from pathlib import Path
from scripts.roadmap_status import assignments, nodes, outside_stages

page = json.loads(Path("verification/m40-roadmap-history/milestones.json").read_bytes())
for sha in ("7fb35944", "fca746e3", "768196c8", "784ef47d", "26121634", "8b17dfc8", "c873700b"):
    doc = subprocess.check_output(["git", "show", f"{sha}:docs/ko/roadmap.md"])
    outside = list(outside_stages(assignments(doc.decode()), nodes(page)))
    print(sha, len(outside), sum(item["state"] == "CLOSED" for item in outside))
PY
```

## Reproduction

Run in a repository with full history. Only the temporary clone changes checkout. The [fixed input and raw timings](https://github.com/hyophyop/qmtl/tree/next/verification/m40-roadmap-history) exclude issue bodies and credentials.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python"
  uv run --locked python -m pytest -q -p no:cacheprovider -W error \
    tests/scripts/test_roadmap_status.py tests/scripts/test_roadmap_history.py
  tmp=$(mktemp -d)
  git show 8e5134d791dbb7f8edf0a279a4c774fdde5ed8ae:scripts/roadmap_history.py >"$tmp/before.py"
  git clone --local --quiet --no-checkout . "$tmp/repo"
  for rev in 8b17dfc8 bc50b0e3; do
    git -C "$tmp/repo" switch --quiet --detach "$rev"
    uv run --locked python -m scripts.roadmap_history_probe "$tmp/before.py" "$tmp/repo"
  done
  for rev in bc50b0e3 8b17dfc8; do
    git -C "$tmp/repo" switch --quiet --detach "$rev"
    uv run --locked python -m scripts.roadmap_history_probe "$tmp/before.py" "$tmp/repo" --reverse
  done
)
```
