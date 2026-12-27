# M5 executor latency and placement trials

**Decisions and recording agree. Low-latency placements remain unqualified.** The [workload and criteria](replay.md) set 5ms each for a single B1 action and queue residence, with zero permitted misses. Passing one run gives no guarantee for other paths.

[Raw timestamps and fingerprints](https://github.com/hyophyop/qmtl/tree/next/verification/m5-latency) cover 53 runs on one e65418b5 kernel build. The host ran macOS 26.5.2 arm64, Apple M1 Max, GHC 9.14.1, `-O1 -threaded +RTS -T -N2`, OS scheduling and concurrent development work. Files use ns with observed clock granularity of 1μs. Each SDK example serialized the same declaration. Startup, declaration, input parsing and preparation with 60 bars have separate costs. The comparison starts within the kernel. There were zero SDK crossings per quote.

**Compiler correction** — The raw M5 latency, account action and limit samples recorded shell default 9.14.2 under `ghc`. The [project](https://github.com/hyophyop/qmtl/blob/276cfb1a/cabal.project) and builds used 9.14.1. Preserve the raw files. The [updated collector](https://github.com/hyophyop/qmtl/blob/9b6a62c2/scripts/build_identity.py) checks the Cabal compiler and matches the measured bytes against that build.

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

## Account actions with recovery records

The [raw clocks and reports](https://github.com/hyophyop/qmtl/tree/next/verification/m5-actions) cover a separate serial trial on the same host. Four synthetic paths at `6b50afc6` ran 128 times each with file and local socket sinks. Each event in Python 3.11 checked the entire committed prefix against Haskell replay. The account transition, consumption and command committed to SQLite WAL before any write to the sink. Settings were `synchronous=FULL` and `fullfsync=on`. Values are ms from receipt to last required byte or final decision. The replacement budget was 8ms. Others used 5ms.

| Action | Count per sink | File p50 / p99 | Misses | Socket p50 / p99 | Misses |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 2,560 | 18.825 / 112.589 | 2,557 | 18.559 / 116.092 | 2,558 |
| Required | 1,408 | 22.649 / 123.283 | 1,408 | 22.130 / 139.238 | 1,408 |
| New | 512 | 22.712 / 83.878 | 512 | 22.650 / 104.442 | 512 |
| None | 512 | 7.833 / 46.416 | 509 | 7.704 / 53.429 | 510 |
| Cancel | 256 | 9.204 / 49.825 | 256 | 9.058 / 30.249 | 256 |
| Amend | 256 | 17.263 / 82.040 | 256 | 16.939 / 97.007 | 256 |
| Replace | 256 | 62.672 / 167.441 | 256 | 63.897 / 182.669 | 256 |
| After final | 128 | 86.171 / 175.835 | 128 | 80.857 / 182.669 | 128 |
| Overlap | 128 | 37.196 / 88.941 | 128 | 38.040 / 150.307 | 128 |
| Hedge | 128 | 28.672 / 107.661 | 128 | 28.803 / 139.933 | 128 |
| Reject | 640 | 18.325 / 89.652 | 640 | 17.899 / 87.420 | 640 |
| Conflict | 512 | 8.119 / 44.938 | 512 | 7.903 / 45.134 | 512 |

New, amend and replace start at their respective quotes. A standalone cancel starts at its request. A hedge starts at the X fill and ends on the Y order. Replacement includes both cancel and new. Limit six prevents reserving the new leg before final cancellation. Limit nine covers simultaneous obligations of nine. The conflict interval is nested in refusal after retry. A separate 128 revocations blocked an issue after the Y reservation. Per sink there were 1,408 required decisions and 1,664 commands, with zero missing or incomplete commands and zero additional effects on retry. All required decisions missed their deadlines. Samples below 10,000 have no p99.9.

At `1970727a` an additional [predeclared comparison](replay.md) interleaved the default and `process_wal` with the same inputs and kernel. Socket misses over 704 required decisions changed from 704 to 373, p50 from 23.491 to 5.533ms, p99 from 168.459 to 147.274ms. File misses went from 704 to 373. Both socket conditions missed all 64 replacements after final cancellation. Three sender kill points produced no resends under either setting. The process-only option excludes system crashes, power and host loss. Each journal is bound to its setting and the default is retained.

Both trials use synthetic venue ordering for effectiveness, responses and fills. Instrumentation, records and language crossings are included. These serial tests are distinct from scheduled arrivals. Atomic exchange replacement remains untested.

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

## Shared account capacity

The [declared cases](replay.md) ran [3,072 times](https://github.com/hyophyop/qmtl/tree/next/verification/m5-budget) at `8df9da19`. Two native Haskell processes used `+RTS -N1` each with a local socket pair and a shared monotonic clock. Each combination of four loads, three paths and two arrival orders ran 128 times. Cells are p50 / p99 (μs) across 512 reservation or refusal decisions. The smallest observed increment was 1μs. Independent accounts have five units each. The central and delegated paths share five units in total.

| Initial lines → requests | Independent | Central | Delegated | Additional requests / successful | Sum of idle units |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3,2 → 3,2 | 1 / 4 | 188 / 4,078 | 1 / 6 | 0 / 0 | 0 |
| 3,1 → 4,1 | 1 / 4 | 182 / 15,767 | 35 / 906 | 256 / 256 | 0 |
| 3,2 → 5,5 | 1 / 4 | 172 / 2,676 | 116 / 1,103 | 512 / 0 | 1,280 |
| 5,0 → 5,5 | 1 / 4 | 161 / 6,813 | 35 / 1,373 | 256 / 0 | 0 |

Both central requests start at the same version. All 1,024 second-request conflicts were rechecked. In the first row the median round trip was 128μs, write completion to read 29μs, owner processing 5μs and retry round trip 111μs. Read time includes socket delivery and queuing. Setup and return medians were 144 and 105μs centrally, 152 and 113μs under delegation. Row two's extension took 117μs at p50 and 1,040μs at p99. Row three left all five units idle on every delegated trial. In row four the first arrival won centrally while the holder of the five-unit line won under delegation. Both paths had zero overdrafts.

The trial proved non-transmission and reclaimed all lines after synthetic reservation. It excludes persistence, dispatch, fills and cross-machine latency. `test/Budget.hs` separately exercises 756 combinations, late and duplicate fills, confirmed cancellation, expiration, generations and a return from another parent. With a desk limit of ten only one of two requests for six can succeed in either order. If four are held and one fills within a five-unit line, the parent has zero available until confirmed cancellation and return, then four.

## One registered operation

At `9d4ca4c9` run Python, Rust, Rust and Python, alternating the order of built-in B1 and registered `netEdge@1` within each pair. Each [recorded run](https://github.com/hyophyop/qmtl/tree/next/verification/m5-latency/operation) includes one nonjudging prefix and 200 quotes 50ms apart. The baseline has a restore marker. The extension receives signal zero, valid through the final quote. Both produce the same decisions and orders at five ticks. Compare all quote frames excluding only signal position. One process per SDK declared all examples, including startup, serialization and exit. Python took 398.321ms and Rust 13.471ms. Quote processing makes zero SDK calls.

| Path | Freeze to decision p50 / p99 (µs) | Receipt to decision p50 / p99 (µs) | Receipt to log completion p50 / p99 (µs) | Decisions over 5ms | Required sends completed |
| --- | --- | --- | --- | --- | --- |
| Built-in | 14 / 58 | 141 / 7,504 | 268 / 9,454 | 13/800 | 4/4 |
| Registered | 15 / 228 | 143 / 6,252 | 271 / 6,457 | 9/800 | 4/4 |

Runs used the same M1 Max with `+RTS -T -N2` and a recording file while builds and checks ran on the host. Logs contained 342,952 and 340,692 bytes respectively. Each arm sent 232 bytes. Both had late decisions. The 5ms threshold for the extension is comparative. Four pairs cannot establish causal cost or deadlines for arbitrary user code.

```sh
uv run --locked python -m scripts.latency_run /tmp/qmtl-operations --groups operation
uv run --locked python -m scripts.latency_report /tmp/qmtl-operations
```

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
uv run --locked python -m scripts.budget_trial verification/m5-budget
uv run --locked python -m scripts.budget_trial --run "$out/capacity"
uv run --locked python -m scripts.action_report verification/m5-actions/raw.json.gz
uv run --locked python -m scripts.action_report verification/m5-actions/paired.json.gz
uv run --locked python -m scripts.action_trial "$out/actions.json.gz"
uv run --locked python -m scripts.action_trial --paired "$out/paired.json.gz"
uv run --locked python -m scripts.market_observations "$out/market" --fetch --capture 12 1796119551752000 1796119561752000 peak
uv run --locked python -m scripts.latency_run "$out/first" --capture "$out/market"
uv run --locked python -m scripts.latency_run "$out/reverse" --groups normal placement --reverse
uv run --locked python -m scripts.latency_report "$out/first" --summary "$out/readout.json"
uv run --locked python -m scripts.placement_trial "$out/first" "$out/placement.json"
```

## M9 dispatch latency controls

Keep the [account actions](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/account_actions.json) and [commit boundary](../architecture/execution.md). One cycle of [control inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/ready_dispatch.json) requires 11 decisions and 13 commands per sink. Count the withdrawn hedge and legitimate refusals separately. Unissued and unfinished decisions must stay in the required denominator. Replacement has 8ms from the change quote through cancellation and the new command’s last byte. Other actions have 5ms from initial input. Completion exactly at the deadline qualifies.

Distinguish original individual arrivals from prepared synthetic inputs. After the initial group, each group whose first key appears in `triggers` advances the schedule by 12ms for normal input or zero for a burst. A group dependent on an earlier send cannot arrive before that send’s last byte. Other waiting inputs age in the queue. Synthetic source times are separate from elapsed host time. Alternate order and sink and compare instrumentation, commit unit and synchronization one at a time on identical inputs. Exclude the weaker durability control from adoption.

Find the first crossing for each decision with nonoverlapping waiting, calculation and authority checks, recording and writing intervals. Report sink bytes, kernel traffic, peak backlog, recovery, final input completion and elapsed times including logging and probes. Elapsed time outside thread CPU alone cannot establish device latency. SDK lookups form a separate population without order deadlines.

See the [dispatch comparison](dispatch.md) for results using matched inputs and delivery guarantees.
