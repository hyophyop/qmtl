# M13 channel and path comparisons

**Synthetic inputs exercise formats and decisions.** The mock commands for both exchanges first diverged at the second observation. Keep the current subscriptions. Concurrent feeds, six connections in Tokyo, changes to physical counts, hosts or operating systems, and field measurements were omitted. All μs values below are inputs to independent examples.

## Finding the first difference

Replay the [fixed inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/network_channels.json) of the [market data contract](../contracts/market_data.md) independently for each feed. Reaching the minimum bid size marks a mock new order, falling below it marks a mock cancel. The comparison grants no read or order rights.

| Feed | Accepted sequence | Positions at or above threshold | Mock commands by update or position |
| --- | --- | --- | --- |
| Binance JSON | 41, 42, 44, 47 | 2, 3 | 42 new, 47 cancel |
| Binance SBE | 41, 43, 44, 47 | 3 | 44 new, 47 cancel |
| Predict top | 1, 2 | 2 | 2 new |
| Predict full | 1, 2 | None | None |

- **Binance** · Threshold 2.5. In the same session and symbol, 41 and 47 matched on prices and sizes. Arrival times tied on 41. Only one feed carried each of 42 and 43. Bid sizes at 44 differed at 3 and 4. Exclude old generation 48 and duplicate 47. Last expiries are 172 and 173μs, 50μs after each receipt. A jump in update ID alone cannot identify a gap. This JSON example uses a single `bookTicker` body.
- **Predict** · Threshold 40. The first top projections matched. At the second position, bid size changed from 30 to 50 only on the top feed, while second-level bid size changed from 20 to 25 in the full book. The feeds lack a common event ID. Neither source time nor depth transfers to the top feed. Pending settlements stay separate from regular levels.
- **Recovery** · After read revocation, gaps, disconnects, session changes or same-feed conflicts, the trial must not borrow a healthy copy from another feed. Reopen the reference feed and verify its subscription, grants, freshness and required depth for that generation. For immediate matching also verify market and trading status independently. Repetition of identical full state with a later source timestamp preserves expiry and blocks subsequent regression to older state.
- **Costs** · Uncompressed input sizes are 272 bytes for 4 JSON messages, 396 for 6 SBE messages, 262 for 2 top updates and 504 for 2 full updates. Event counts and contents differ by format. The [cost comparison](https://github.com/hyophyop/qmtl/blob/next/python/qmtl_runtime/channel_compare.py) calculates deltas for supplied parsing, normalization and copy times and bytes copied only across matching feed, session, generation, frame boundaries and ordered originals. These costs are `null` in this report.

## Freezing choices before evaluation

The [independent path example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/path_experiments.json) freezes choices on six closed events and scores the next two. Keep required path 8. Charge 100μs per miss and 5μs for preparation plus 3μs for overlap once per change. Unknown paths without a subscription receive no invented costs. The table covers all uniform draws from the same recording. At least four healthy paths must remain after a reduction.

| Target | Subsets | Subsets costing 11μs / 15μs / 116μs after the cut | Subsets with misses | Simulated transition |
| --- | ---: | ---: | ---: | --- |
| 1 | 1 | 0 / 0 / 1 | 1 | Below minimum |
| 2 | 7 | 1 / 1 / 5 | 5 | Below minimum |
| 4 | 35 | 15 / 10 / 10 | 10 | Eligible |
| 6 | 21 | 15 / 5 / 1 | 1 | Eligible |
| 8 | 1 | Unchanged at 3μs | 0 | Retain |

Removing each path separately increased prefix totals by 8, 7, 6, 5, 4, 3, 0 and 0μs. Among all 28 six-of-eight combinations, paths 1–6 minimized the prefix cost. Requiring path 8 made 1–5 and 8 best on the prefix, then an 8μs arrival and a miss cost 116μs after the cut. It was the only six-path subset with a miss. A separate experiment started with these six paths already subscribed and replaced one. Without scoring future data from unopened path 7, the lowest contributing optional path was 5. All allowed swaps bringing in 7 cost 11μs and retaining the set cost 108μs. This case shows no advantage for the contribution rule over other swaps.

## Replacement and rollback

The [transition decision](https://github.com/hyophyop/qmtl/blob/next/python/qmtl_runtime/path_transition.py) checks fixed requests, recovery reserves, minimum tenure, generation and cost limits. Charge slots, connection attempts and control requests once during preparation. Recheck after waiting for subscription and the first valid copy. Commit the new recovery target first and count older connections until close confirmation. An aborted candidate's connection generation must not be reused.

Under the [address and technique criteria](network_cost.md), only the last of eight synthetic address cases warrants review. No live address was selected. N01–N20 each have a bottleneck and rollback metric. The [comparison](https://github.com/hyophyop/qmtl/blob/next/python/qmtl_runtime/path_trial.py) evaluates off, observe, one applied technique and rollback for the same venue, host, period, build and workload. Hold on worse misses, duplicates, deadlines or throughput at any consumer or mock peer, or incomplete resource, recovery or reconciliation evidence. Review never applies a change automatically. All 15 normal, burst and disconnect combinations for 1, 2, 4, 6 and 8 paths and all 20 techniques remain unmeasured.

## Reproduction

Run in the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md). Both reports only read inputs. Tests compare `result` with independent expectations.

```sh
export PYTHONPATH="$PWD/python:$PWD"
uv run --locked python -m scripts.channel_study
uv run --locked python -m scripts.path_study
uv run --locked python -m pytest -q tests/test_network_examples.py tests/runtime/test_channel*.py tests/runtime/test_path_{search,transition,trial}.py
```
