# World review and recovery across two markets

When two strategies share an account, a reservation in one slot affects [when the other slot can confirm its net](recording_summary.md).

[M18](../roadmap.md#m18) compares three actions for [strategy M](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_review.json). The [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/market_review.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/market_review.rs) examples use the same declaration. The [recording world contract](../contracts/core_loop.md) defines authority, review and amendments. The tests send no market orders.

## What the author sees

1. Read the primary market X and supported review capabilities in `ready()`. Check alignment, zero history bars and first consumers in `explain`. The quote template's 60 bars do not apply to M.
2. `X41` is unavailable until Y arrives. `Y501` at row 2 produces the first bid intent for X. Keep the order on `Y502` and amend its price from 4 to 5 ticks on `X42`. Repeated quotes and fills have no duplicate effect. The three X and five Y quote arrivals end at applied positions X43 and Y504.
3. No decision differs across the ten rows in evaluation, worker simulation and review. Evaluation has hypothetical commands and simulation has recording commands. A candidate shows commands only in its simulation. After approval the operator must still activate, apply and reconcile before recording.
4. Interrupt the DAG Manager or world after posting `O8`. Lookup from the other language shows `recheck_required`. Resume the original key to verify recovery evidence, then have the operator recheck. The amendment `M9`, fill `F8` and new order `O10` each appear once. In both directions a repeat resume yields the same receipt and ledger.

| Recording cut | Commands | Fills | Outstanding lots | Cash | Holdings | Fees | Net at mark | NAV | Confirmed attribution |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First open | 1 | 0 | 1 | 100,000 | 1 | 0 | 0 | 100,400 | Pending |
| Reconciled run ending at row 7 | 2 | 1 | 0 | 99,490 | 2 | 10 | 90 | 100,490 | 90 |
| All 10 rows | 3 | 1 | 1 | 99,490 | 2 | 10 | 290 | 100,690 | Pending |

The final mark is 6 ticks for X. Reserving 5 ticks plus fees leaves 98,980 available cash. Exclusion estimates, venue responses and measured PnL are unset. The middle row is a separate run ending after the seventh input.

- Removing each capability in turn identified its first consumer. With `partial_quotes` missing, both installed SDKs report `output.partial`. Evaluation and simulation remain available. Losing a capability after approval blocks recording while permitting stops and reconciliation.
- If X expires as the first pair arrives, distinguish preparation at row 1 from failure at row 2. Even a usable judgment at row 3 preserves the failure. A late fill cannot borrow a price from an unposted amendment. The account limit of 12 lots prevents activating 10 and 3 lots together.

## Work through the first valid judgment

The [earlier implementation](https://github.com/hyophyop/qmtl/commit/3165674620c12cf819860f3c559f515516541b59) replayed a growing prefix for each quote. The [revised implementation](https://github.com/hyophyop/qmtl/commit/61008b248369227973e2021aa31a90ee12aaceb7) first inspects the shortest prefix containing all declared markets. If it yields no usable judgment, search the full input once more. Separately compare those transitions against the complete reference and incremental replays.

The [probe](https://github.com/hyophyop/qmtl/blob/next/scripts/assessment_probe.py) alternated 128 pairs per condition after three warmups on macOS 26.5.2 arm64 with Python 3.11.18. Aside from clock readings, the assessment evidence matched for identical inputs. The interval includes kernel messages, clocks, result encoding and flushed measurement logs. HTTP, service journaling and external sends are outside it. The table shows the separate run.

| Input | Exchanges | Request + reply bytes | First judgment p50 (ms) | Total p50 (ms) | p95 (ms) | p99 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single-market B1 | 3 → 3 | 32,192 → 30,907 | 1.410 → 1.334 | 3.785 → 3.475 | 8.252 → 6.549 | 11.239 → 8.584 |
| Ten events on two markets | 4 → 3 | 10,953 → 9,067 | 0.707 → 0.479 | 1.540 → 1.300 | 3.298 → 2.689 | 4.282 → 3.738 |
| 32 X then 32 Y | 35 → 3 | 363,846 → 59,282 | 21.766 → 1.661 | 25.011 → 4.860 | 55.202 → 10.572 | 75.529 → 17.309 |
| 64 X only | 66 → 3 | 1,188,373 → 47,765 | None | 63.390 → 4.137 | 84.179 → 7.655 | 168.120 → 9.778 |

Across the four conditions, cumulative time fell from 13.023s to 2.035s, request bytes from 40,251,264 to 7,181,824 and reply bytes from 163,955,328 to 11,636,864. In the run concurrent with another CI suite, cumulative time fell from 18.102s to 3.256s while B1 total p99 rose from 25.634ms to 26.519ms. Both records are retained.

## Synthetic load on two markets

Across the [installed build](https://github.com/hyophyop/qmtl/commit/c391ad51ed615a0af148d7ba8d23f9fddffa562d), 4,000 decisions, 184 alignment holds and 1,920 mandatory commands matched the [independently computed sequence](https://github.com/hyophyop/qmtl/blob/next/scripts/market_cases.py). No commands were missing, duplicated or incomplete. **Only normal arrivals met every required 5ms send deadline.** Bursts missed deadlines. No live execution authority or real-time qualification was granted.

The host was an Apple M1 Max running macOS 26.5.2 and GHC 9.14.1 with `-T -N2`, default CPU affinity and a queue of 64. Each condition had eight runs without warmup. Both the recording file and local socket pair received declarations in Python, Rust, Rust, Python order. The installed examples each printed 1,482 bytes of declarations. A separate process invocation took 134.201ms for Python and 605.232ms for Rust. M was identical across SDKs and the same kernel made the event decisions. SDK grouping cannot establish a language speed advantage.

X and Y alternate. `normal` delivers 200 events at 50ms intervals and `control` delivers 20 at one-second intervals. `burst` delivers 80 simultaneously and 60 more every 50ms. `delayed` adds an 80ms worker stall at the first input of the same stream. Freshness uses input time and delay uses a monotonic host clock. Apply 5ms separately from receipt to dequeue, to decision and to completion of each obligation. The last endpoint is confirmed rejection for a hold, decision for other no-command actions and last byte written for commands.

| Condition | Received | Held | Queue misses | Decision misses | Obligation misses | Required sends | Send misses | Send p50 (ms) | p95 | p99 | Max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| normal | 1,600 | 8 | 0 | 0 | 0 | 800 | 0 | 0.651 | 0.724 | 0.791 | 1.700 |
| control | 160 | 160 | 0 | 0 | 0 | 0 | — | — | — | — | — |
| burst | 1,120 | 8 | 62 | 64 | 68 | 560 | 33 | 0.984 | 5.100 | 5.700 | 5.915 |
| delayed | 1,120 | 8 | 640 | 648 | 648 | 560 | 328 | 82.586 | 86.778 | 87.642 | 88.184 |

Each row pools samples within a condition and uses nearest rank. Counts below 10,000 omit p99.9. The after-next fraction requires a subsequent quote. Pending includes both pre-queue and in-flight work. Recovery measures time to an empty backlog from the first normal arrival after the burst.

| Condition | Send p99 Python / Rust (ms) | File / socket (ms) | Queue p99 (ms) | Decision p99 (ms) | Obligation p99 (ms) | After next quote | Peak pending | Max recovery (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| normal | 0.740 / 0.914 | 0.812 / 0.779 | 0.136 | 0.197 | 0.767 | 0 / 1,592 | 1 | — |
| control | — | — | 0.111 | 0.197 | 0.201 | 0 / 152 | 1 | — |
| burst | 5.758 / 5.591 | 5.820 / 5.300 | 5.610 | 5.640 | 5.700 | 632 / 1,112 | 80 | 0 |
| delayed | 86.778 / 87.872 | 87.872 / 87.443 | 87.648 | 87.655 | 87.655 | 640 / 1,112 | 81 | 37.293 |

All 16 burst runs recovered within one second during continued arrivals, although seven unstalled and all eight stalled runs missed deadlines. Maximum queue wait was 88.194ms. The 32 runs wrote 117,712 command bytes, 1,980,664 log bytes and 2,611,872 measurement bytes. Execution CPU totaled 1.163s and the largest observed RTS heap was 12MiB.

Each phase forces its result before reading the clock. Every transition is logged. Before a required command the log is synced with `fileSynchronise`. Across 4,000 rows log writes took 0.087ms at p99 and the sync phase took 0.516ms at p99. Work after a decision also affects the next input's queue wait. The interval includes simulated local replies and local writes. HTTP services, a durable recovery journal, remote receipt, acceptance and fills are outside it.

### Repeat after reinstalling

The [single install-and-run command](https://github.com/hyophyop/qmtl/commit/fe6d3feccad3757154d73a3788707b1c75b2d7a3) ran 32 more trials during local CI. With the same kernel, all per-case decision logs and commands matched the first run. Timing is reported separately.

| Condition | Queue misses | Decision misses | Obligation misses | Missed / required sends | Send p99 (ms) | Max recovery (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| normal | 2 | 2 | 2 | 0 / 800 | 3.942 | — |
| control | 1 | 1 | 2 | — | — | — |
| burst | 175 | 180 | 183 | 91 / 560 | 23.635 | 0 |
| delayed | 641 | 649 | 649 | 328 / 560 | 109.639 | 62.254 |

Even when every required send under normal arrivals finished on time, some decision deadlines were missed. CPU totaled 1.426s with 2,613,381 measurement bytes. Command and log byte counts matched. These runs cannot isolate the effect of host conditions and scheduling on the slowdown.

## Reproduction

Prepare the [build environment](../contracts/first_run.md). The first command rechecks the [archived runs](https://github.com/hyophyop/qmtl/tree/next/verification/m18-review). The rest install the wheel and Rust package in isolation, exercise review and recovery and run a fresh synthetic load. Timing can vary.

```bash
uv run --locked python -m scripts.latency_report verification/m18-review
uv run --locked python -m scripts.latency_report verification/m18-review/concurrent
out=$(mktemp -d)
bash scripts/check_install.sh --market-review "$out/review"
uv run --locked python -m scripts.latency_report "$out/review" --summary "$out/summary.json"
```

Compare the first judgment using the following commands. The [archive checks](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_market_review_archive.py) compare inputs, evidence and call counts with the earlier run. Functional and timing criteria are assessed separately.

```bash
root=$(mktemp -d)
git worktree add --detach "$root/before" 3165674620c12cf819860f3c559f515516541b59
(cd "$root/before" && cabal build exe:qmtl-kernel)
before=$(cd "$root/before" && cabal list-bin exe:qmtl-kernel)
cabal build exe:qmtl-kernel
PYTHONPATH=python uv run --locked python -m scripts.assessment_probe \
  "$(cabal list-bin exe:qmtl-kernel)" --pairs 128 \
  --before "$root/before/python/qmtl_runtime/assessment.py" --before-kernel "$before"
git worktree remove "$root/before"
```
