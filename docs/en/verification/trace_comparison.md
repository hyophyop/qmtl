# First differences between two runs of one recording

If the strategies start with different seeds, see [how to read the first state difference and its versions](comparison_state.md).

[Recording comparison](../contracts/strategy_authoring.md) takes two runs from one session. The [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/compare_recordings.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/compare_recordings.rs) examples take a project profile and two request IDs. Inspect `first` in `left.compare(right)`, then subtract one from the row number to inspect both `trace()["rows"]` entries.

## Observed coverage

Selected results from [ten independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/trace_comparison.json) follow. A dash means the aligned prefix contained no such difference.

| Pair | Aligned rows | First decision difference | First private state difference | First command difference |
| --- | ---: | ---: | ---: | ---: |
| 60 versus 30 bars | 6 | 1 | — | 1 |
| Add `armed` to the original | 15 | — | 1 | — |
| Add a three-tick filter on `previous` | 15 | 11 | 10 | — |
| Edit both writes and gate the buy output | 15 | 2 | 1 | 2 |
| Require the latest close versus allowing an earlier close | 11 | 1 | 1 | 2 |
| Expiry at 100ms versus 102ms | 6 | — | — | — |

- A shorter window changed the empty set on quote 41 to one lot at four ticks and produced hypothetical command O8. Evaluation and simulation of the same strategy had identical command bodies with distinct `hypothetical` and `simulated` labels. Neither establishes a fill or performance.
- Changing expiry produced `misaligned`. Row 7 contained an automatic timer at 110 on the left and a quote at 111 on the right. Comparison stopped there. `day1` and `gap` had different inputs and zero compared rows.
- [Installed tests](https://github.com/hyophyop/qmtl/blob/next/scripts/trace_comparison_checks.py) covered 48 calls through four synchronous and asynchronous paths. Repeated comparisons and a service restart left the simulation stopped after its first judgment at row 1. Explicit resumption in the other language preserved the original receipt and completed 15 rows. Revocation refused reads until the new grant. Comparing one run to itself uses one read. Two distinct runs use the observed prefixes of each without assuming simultaneous snapshots.

## Cost and reproduction

In the [measurements](https://github.com/hyophyop/qmtl/tree/next/verification/m26-trace-comparison), A compares two traces at the Gateway. B compares them inside the DAG service that owns the recording. For each version we paired client computation from two full trace reads with one `compare` call over the same inputs and runs. All reported evidence matched on each iteration.

| Input | SDK–Gateway HTTP round trips, full reads → comparison | Gateway–DAG comparison HTTP round trips, A → B |
| --- | ---: | ---: |
| 15 rows with state edits | 25,681 → 1,944B | 23,413 → 3,676B |
| 512 historical bars with identical decisions on 96 rows | 136,588 → 1,262B | 134,314 → 2,731B |

Each link went from two connections to one in the indicated comparison. A separate byte count covered HTTP headers and bodies. We measured the internal link by replaying the Gateway code against its read-only receipt journal. Totals exclude the authorization link, TCP headers and startup.

| Pairs · rows | A full reads | A comparison | B full reads | B comparison |
| --- | ---: | ---: | ---: | ---: |
| 256 · 15 | 6.784 / 7.924 / 8.602 | 4.794 / 5.511 / 6.661 | 7.155 / 10.404 / 18.474 | 4.234 / 6.786 / 10.854 |
| 256 · 96 | 16.061 / 19.392 / 24.860 | 11.580 / 14.720 / 22.035 | 16.322 / 19.797 / 23.626 | 8.555 / 10.149 / 11.777 |
| 512 · 15 | 6.908 / 8.010 / 9.011 | 4.824 / 5.590 / 6.386 | 6.863 / 8.368 / 10.819 | 4.050 / 4.876 / 5.922 |
| 512 · 96 | 16.119 / 20.064 / 28.499 | 11.709 / 14.883 / 19.017 | 16.513 / 19.719 / 27.608 | 8.736 / 10.856 / 13.625 |

Values are p50 / p95 / p99 in ms. Three warm-ups per path preceded alternating calls timed from the SDK invocation through validation and a flushed summary log. On B, p99 and total time decreased relative to full reads for both inputs and both rounds. Comparing just the A and B comparison calls, p99 rose from 6.661 to 10.854ms for 256 pairs of 15 rows. The maximum for 512 pairs of 96 rows was 27.101ms on A and 21.672ms on B. Versions ran at different times alongside local CI. We skipped field measurements and live orders. This test does not assess strategy deadlines.

We used macOS arm64, Python 3.11.18 and the [local service setup](services.md). Reproduce with the two versions sharing the same kernel source.

```sh
root=$(mktemp -d)
git worktree add --detach "$root/a" 31d63b562ed01d0102d1ce490c69c96072f03803
git worktree add --detach "$root/b" 3be07f044b4befb582a1f1f59a8cbb2bbeb216c2
for tree in a b
do
  (cd "$root/$tree" && cabal build exe:qmtl-kernel)
done
for run in a-256 b-256 b-512 a-512
do
  (cd "$root/${run%-*}" &&
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/python:$PWD" \
    uv run --locked python -m scripts.trace_comparison_probe --pairs "${run#*-}")
done
```
