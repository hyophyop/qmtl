# M5 executor latency and placement trials

**Decisions and recording agree. Low-latency placements remain unqualified.** The [workload and criteria](replay.md) set 5ms each for a single B1 action and queue residence, with zero permitted misses. Passing one run gives no guarantee for other paths.

[Raw timestamps and fingerprints](https://github.com/hyophyop/qmtl/tree/next/verification/m5-latency) cover 53 runs on one e65418b5 kernel build. The host ran macOS 26.5.2 arm64, Apple M1 Max, GHC 9.14.1, `-O1 -threaded +RTS -T -N2`, OS scheduling and concurrent development work. Files use ns with observed clock granularity of 1μs. Each SDK example serialized the same declaration. Startup, declaration, input parsing and preparation with 60 bars have separate costs. The comparison starts within the kernel. There were zero SDK crossings per quote.

## Decisions and dispatch

One market delivered 200 B1 quotes at 50ms spacing. Times in μs include the first event. Direct uses the fixed declaration. Python and Rust use declarations created by their respective SDKs. STM and ring add a handoff of capacity 64 to the Python path. An independent producer runs without waiting for previous decisions. The trace separates schedule, receipt, handoff start, dequeue and processing.

| Path | Forward p50 / p99 | Misses | Reverse p50 / p99 | Misses |
| --- | ---: | ---: | ---: | ---: |
| direct | 139 / 886 | 0 | 141 / 5,028 | 3 |
| Python | 144 / 1,960 | 0 | 144 / 1,899 | 0 |
| Rust | 139 / 6,198 | 3 | 141 / 557 | 0 |
| STM | 156 / 6,777 | 4 | 153 / 3,955 | 2 |
| ring | 147 / 1,935 | 0 | 145 / 2,491 | 2 |
| socket | 114 / 3,276 | 1 | 133 / 1,314 | 0 |

- Timing ends at decision for no order, confirmation for rejection, and the last byte to the recording file or local socket for an issue. Timers start at scheduled expiry. Trials compare independent required commands, input, port results and writes. The one-second control has 20 quotes, 20 timers and 20 final cancellations. The 40 decisions in the first two classes had 2 and 3 misses. Another B1 run with 20 quotes, two F8 notices and final expiry made 22 decisions, recorded one new order and held 2 lots at the end.
- With 80 simultaneous arrivals and 60 more regular inputs in forward order the first consumer stalled for 150ms. Backlog cleared 103.947ms after normal traffic resumed for STM and 103.468ms for ring. Both missed 82 deadlines. Original inputs waiting upstream at saturation are included. Interruptions before publication and during a read were followed by 1,024 reuses of a single slot with one writer and one reader.
- Injecting a 65ms decision stall, an 80ms send stall and both on the same event gave respective maxima of 68.132, 81.211 and 149.740ms. A 150ms logging stall led to 151.578ms. For 2,000 recording inputs at 1ms intervals, new orders, amendments and cancellations missed 11, 10 and 10 of 500 each. A separate 500 limit refusals missed 17. The 499 intervals from cancellation through confirmation to a new order triggered by an independent quote are separate. Atomic replacement, post-fill hedge and reservation conflict latency on this basis remain unmeasured.
- The `explicit` control forces selected values at stage boundaries. Default runs retain normal evaluation. Allocation uses worker counters. Copy metrics cover GC copies and input/output sizes. The memory estimate integrates the last reported RTS heap in use. Total copies and process residency are unmeasured. Logging and instrumentation ran during the trial. `flush` synchronizes the observation log before writes. Socket latency excludes [recovery record creation](progress.md), external effect, reply and fill.

## Recorded arrivals at original spacing

Replay used separate files for the same 10 seconds on 2026-12-01 UTC in the [channel study](replay.md). B started at its inventory ceiling and sent nothing. File order and collector intervals in μs were retained. Decision time uses ms while preserving order and sizes within each ms. Exchange sequences and actual application order across venues are unknown. Here 5ms is a comparison threshold.

| Channel | Rows | p50 μs | p99 μs | p99.9 μs | Over 5ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Binance Futures · book_ticker | 11,197 | 3,710 | 87,966 | 90,195 | 5,049 |
| Bybit · book_ticker | 354 | 143 | 2,801 | — | 0 |
| Binance Futures · quotes | 308 | 142 | 2,660 | — | 0 |
| Bybit · quotes | 261 | 133 | 2,335 | — | 1 |

The first failing trace in `synthetic` preserves a checker error that counted the leading offset twice. Revision 0bf694a7 corrected it before repeating all four. The burst reached 803 waiting inputs. Sender lag itself had p99 of 11.940ms. This trial does not establish market capacity or fills.

## Two consumers and cost

Both consumers produced matching state and command records on 1,200 events each over 60 seconds. The two letters represent spread and 60-bar range with independent incremental L or in-process shared I. B follows A's processing and logging. Full independent recomputation calculated the range 2,400 times.

| Layout | Forward misses A / B | Reverse misses A / B | Spread / range computations |
| --- | ---: | ---: | ---: |
| LL | 4 / 10 | 5 / 11 | 2,400 / 2 |
| II | 9 / 18 | 8 / 13 | 1,200 / 1 |
| IL | 2 / 5 | 2 / 14 | 1,200 / 2 |
| LI | 5 / 10 | 1 / 9 | 2,400 / 1 |

The [selection policy](../architecture/placement.md) used 75 windows of 16 events each. The first covers warmup. The final 4, 16 or 64 of the next 64 windows inform selection. The last 10 are for comparison. With a known departure, comparison lasts two windows followed by the common A-only path. Experimental prices per CPU ns, network byte, heap MB-second and storage byte were 1, 10, 1,000 and 5ns. Local network use was zero. Setup estimates include another startup and one overlapping first window. Search request time was charged separately. The margin is excluded from actual spending.

With minimum and lower 20th percentile, 0, 1 or 2 cost spikes, different window counts and departures, 72 simulated choices produced 36 switch candidates and 36 holds. None had positive paired savings after preparation and search. All 64-window cases held. The trials did not change an operational deployment. In the separate synthetic cost table, pruning nine plans to five missed three eligible options and cost 10 extra. R was assessed only in the cost table.

`45b94d39` removed repeated summation over closed orders. Testing before, after, after and before the change on identical 2,000-event recordings yielded median processing time over the last 500 rows of 243, 90, 71 and 218μs. Median allocations were approximately 248, 74, 74 and 248KB. All four output fingerprints matched. Later builds require new timing evidence.

## Reproduction

After [environment setup](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md), `test_latency_archive.py` checks the retained results. Write new runs to a fresh directory. Verify external files by digest and original location.

```sh
bash scripts/run_ci_local.sh
export PYTHONPATH="$PWD/python"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
cargo build --locked --manifest-path rust/qmtl-sdk/Cargo.toml --example strategies
uv run --locked python -m pytest -q tests/runtime/test_latency*.py
uv run --locked python -m scripts.latency_report verification/m5-latency/synthetic
uv run --locked python -m scripts.latency_report verification/m5-latency/market-placement
uv run --locked python -m scripts.latency_report verification/m5-latency/reverse
out=$(mktemp -d)
uv run --locked python -m scripts.market_observations "$out/market" --fetch --capture 12 1796119551752000 1796119561752000 peak
uv run --locked python -m scripts.latency_run "$out/first" --capture "$out/market"
uv run --locked python -m scripts.latency_run "$out/reverse" --groups normal placement --reverse
uv run --locked python -m scripts.latency_report "$out/first" --summary "$out/readout.json"
uv run --locked python -m scripts.placement_trial "$out/first" "$out/placement.json"
```
