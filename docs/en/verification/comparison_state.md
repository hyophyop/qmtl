# Find the first row where two recorded states differ

Two strategies with different seeds can write the same value at their first decision. In the `late` example from [#2241](https://github.com/hyophyop/qmtl/issues/2241), the first nine of 15 rows agree. On row 10 both reach version 4, but `previous` is true on the left and false on the right. Assuming a difference on row one would hide the interval when they agreed.

## Read the comparison

[Open two runs](trace_comparison.md) in the same `paper` session. Call `left.compare(right)` in Python or `left.compare(&right)?` in Rust. Check `status` and `aligned` to find the common sequence of events before reading `first.private`. The [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/comparison_state.json) put evaluation on the left and simulation on the right. Reversing the comparison swaps the two readings and preserves the row.

| Case | Aligned rows | First state difference | What to look for |
| --- | ---: | ---: | --- |
| `slot` | 15 | 1 | Both sides have version 1. Only the right declares `armed`. |
| `seeds` | 16 | 1 | An initial clock advance exposes the different declarations at version 0. |
| `none` | 15 | 1 | The stateless right side reads `null`. |
| `units` | 13 | 1 | Both show `clip` at 2 lots, but `trail` is 0 ticks on the left and 1 on the right. |
| `late` | 15 | 10 | The states agree before diverging at a common version. |
| `window` | 96 | — | No observed difference in the aligned interval. |

`first.private` alone cannot establish the timing of a decision, command or fill. Inspect `first.decision` and `first.command` separately. Open [each run's rows](run_rows.md) to inspect the underlying observations.

## Evidence available to each reader

- **The service with the histories** starts from each receipt and applies the [recorded comparison contract](../contracts/strategy_authoring.md#recorded-comparison). It refuses version 1,000 on row 15 even after finding a difference on row one. The earlier reader accepted all seven altered histories. Both complete and partial reads now refuse them. Using the same run twice or comparing different inputs cannot hide an invalid final row.
- **The SDK receiving the first difference** checks what that row establishes. Suppose two strategies start with different seeds, agree and first diverge on row two. They cannot show different values while both remain at version 1. Enumerating every path that retains or writes one boolean through five rows revealed this counterexample. The test compared 1,960 candidate pairs of unequal states over four seed combinations. It included writes that preserve the value.
- Discard a difference on `invalid_response`. The same runs can be compared again. A summary cannot establish the values in omitted rows, why a write happened or whether a strategy computed the correct result.

The [archived results](https://github.com/hyophyop/qmtl/tree/next/verification/m44-comparison-state) in `replay-*` show that each earlier reader accepted 20 of 32 contradictions. Both new versions and the installed readers refused all 32 and returned all 24 original reports intact. Synchronous and asynchronous Python and Rust clients each received 16 edits in both orders. Each path opened 12 runs and compared them 56 times against a read-only server. There were no extra lookups, submissions, resumes, withdrawals or orders. Including health, the request and response bodies totalled 7,239 B and 336,824 B on the common recordings and 7,239 B and 335,582 B for the separate installation.

`sweep-*` compares the ordered Python outcomes of 8,225 histories and 1,130 replies, including removed fields, type changes and numeric boundaries. Readers refused 7,577 histories and 1,085 replies. Other variants include unchanged values and possible alternatives. All classifications agreed before and after removing redundant checks.

## Check costs

We alternated two versions on identical observations and discarded 12 warm-up pairs. Timings include verifying the run IDs, writing the aligned count to a temporary file and flushing it. Opening the two runs and comparing the result with the expected report were outside the timer. Tests ran on a shared arm64 Mac with Darwin 25.5.0, Python 3.11.18 and release Rust builds. One-minute load averages at the start of each input ranged from 9.34 to 12.62.

- **Python combined** covers reading both decoded histories, comparing them and checking the response at the gateway and SDK, in 2,048 pairs. It excludes storage and networking. **Python client** isolates the SDK check of that decoded report in another 2,048 pairs.
- **Rust round trips** use 384 pairs between a synchronous client and a local read-only server with fixed responses. This measures a different workload from either Python phase.
- Each request body was 117 B. Both languages received the same body size for each case. A separate Python observation including HTTP headers measured 1,993, 1,670, 1,981 and 1,309 B per round trip in table order. No live feeds or venue latency were measured.

The table describes **Python combined**. Median pairs come from `initial` and `checked`, each paired with the earlier implementation. The p99 and total columns span four trials of the simplified version. Each total sums 2,048 elapsed times.

| Case | Response body (B) | Earlier → first median (ms) | Earlier → simplified median (ms) | Final p99 (ms) | Final sum (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| slot | 1525 | 0.1284 → 0.1424 | 0.1296 → 0.1196 | 0.1845–0.2343 | 246.24–260.38 |
| units | 1202 | 0.1496 → 0.1795 | 0.1510 → 0.1343 | 0.2119–0.2323 | 278.57–301.31 |
| late | 1513 | 0.1272 → 0.1401 | 0.1282 → 0.1233 | 0.1955–0.2273 | 256.01–267.22 |
| window | 842 | 0.6967 → 0.7603 | 0.6894 → 0.5586 | 0.6958–0.7474 | 1155.16–1193.62 |

The initial implementation checked the state twice. The final version checks units and versions once and skips copying fields when the rows match. Across 16 combinations of input, starting order and build, medians fell by 3.5–19.3% and total times fell by 1.1–19.1% against the earlier version. The p99 fell in 15 trials and rose from 0.1985 to 0.1995 ms in one `late` trial. The maximum for `units` in `fresh` rose from 0.512 to 18.707 ms. We did not isolate the cause of the longest delays on this host.

On 96 rows, median combined time fell by 18.9–19.3% in four trials. Checking **the client report** with no differences also compared the declarations, adding about 1.4–1.5 µs to the median. Rust round trips saw lower medians in five of 16 trials, lower p99 in nine and lower total time in eight. In one 96-row trial the maximum rose from 0.561 to 8.887 ms. The results do not establish a round-trip speedup or a deadline guarantee.

## Reproduce on the same inputs

Set up the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and run from the repository root. Three commits pin the SDKs. The same drivers are copied into `previous`, leaving the library intact. The `previous` runtime supplies common recordings. Builds, decisions and timings stay in the new temporary directory. The `-r` suffix reverses the starting order. The `fresh` runs use new builds. Times vary by host.

```sh
set -eu
previous=3d29e09d0f942bbef2d7e8bd1187cbf62fca281e
initial=4e016feb8343d3c4c4cbf4242b2f1b44badb8440
checked=6056bc0ce5fb57a28068e31a2667dfe1a8b1c5c3
git diff --exit-code "$previous" "$initial^" -- python rust
tmp=$(mktemp -d)
printf '%s\n' "$tmp"
for rev in "$previous" "$initial" "$checked"
do
  mkdir "$tmp/$rev"
  git archive "$rev" | tar -xf - -C "$tmp/$rev"
done
(
  cd "$tmp/$previous"
  cabal build exe:qmtl-kernel
  uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels"
  uv venv --python 3.11 "$tmp/runtime"
  uv pip install --no-index --python "$tmp/runtime/bin/python" "$tmp"/wheels/*.whl
)
cd "$tmp/$checked"
for rev in "$previous" "$initial" "$checked"
do
  sdk="$tmp/$rev/rust/qmtl-sdk"
  cp scripts/comparison_state_cost.rs "$sdk/examples/"
  if [ "$rev" = "$previous" ]; then
    cp rust/qmtl-sdk/checks/world.rs rust/qmtl-sdk/checks/comparison_state.rs "$sdk/checks/"
  fi
  cargo build --locked --release --manifest-path "$sdk/Cargo.toml" \
    --target-dir "$tmp/build-$rev" --example comparison_state_cost --example verify_world
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/comparison_state_replay.py \
    "$tmp/runtime/bin" "$tmp/build-$rev/release/examples/verify_world" >"$tmp/replay-$rev.jsonl"
  cat "$tmp/replay-$rev.jsonl"
done
cmp "$tmp/replay-$initial.jsonl" "$tmp/replay-$checked.jsonl"
for rev in "$initial" "$checked"
do
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/comparison_state_sweep.py \
    "$tmp/runtime/bin" >"$tmp/sweep-$rev.jsonl"
  for order in forward reverse
  do
    if [ "$order" = reverse ] && [ "$rev" = "$initial" ]; then continue; fi
    set --
    if [ "$order" = reverse ]; then set -- --reverse; fi
    PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/comparison_state_probe.py \
      "$tmp/runtime/bin" "$tmp/$previous/python" \
      "$tmp/build-$previous/release/examples/comparison_state_cost" \
      "$tmp/build-$rev/release/examples/comparison_state_cost" \
      --groups 384 --replays 2048 "$@" >"$tmp/time-$rev-$order.jsonl"
  done
done
cmp "$tmp/sweep-$initial.jsonl" "$tmp/sweep-$checked.jsonl"
wc -l "$tmp"/*.jsonl
```

For the installed packages at the current checkout, read the four `comparison_state` lines from `bash scripts/check_install.sh`. To verify the saved evidence without installing, run `uv run --locked python -m pytest -q tests/test_comparison_state_contract.py tests/runtime/test_state_difference.py tests/scripts/test_comparison_state_evidence.py`.
