# M10 public market data reception and decision latency

The [multiple connection contract](../contracts/market_data.md) covers the latest public Binance Spot `bookTicker` snapshot. **One path is the default.** Extra copies can bring earlier observations. The time to record a decision can also increase with workload and reader count. Automatic rotation and live orders are unavailable.

## Starting and stopping in both SDKs

The [Python example](https://github.com/hyophyop/qmtl/blob/next/examples/python/market_data.py) and [Rust example](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/market_data.rs) work offline. The four combinations of installed packages and `local` or `connect` submitted one symbol with an omitted count, one and four, then three symbols with an omitted count, one and four across three groups. Requested connections were 1, 1, 4, 1, 1 and 12. All active counts were zero. The same symbols and decision gave the same graph ID. Changing the plan under the original request ID caused a conflict.

These excerpts request a public connection in an open session. Active count can still be zero when `resume` returns. Use `lookup` to inspect the generation and reason for shortfall in each group's `paths`, plus `observable` and expiry per symbol. Read access, valid quotes and order authority are separate.

```python
from qmtl import Binance

plan = Binance.book_ticker("BTCUSDT", connections=2).latest(1_000_000, 1)
session.register_market(plan, request_id="btc-read")
try:
    session.resume("btc-read")
    status = session.lookup("btc-read")["progress"]
finally:
    session.unsubscribe("btc-read")
page = session.market_history("btc-read", symbol="BTCUSDT")["progress"]["trace"]["page"]
```

```rust
use qmtl::{Binance, Id, Reference};

let id = Id::parse("btc-read")?;
let by = Reference::Request(&id);
let plan = Binance::book_ticker("BTCUSDT").connections(2)?.latest(1_000_000, 1)?;
session.register_market(&id, &plan)?;
let status = session.resume(by).and_then(|_| session.lookup(by));
session.unsubscribe(by)?;
let _latest = status?;
let history = session.market_history(by, "BTCUSDT", 64, None)?;
let page = &history.value()["progress"]["trace"]["page"];
```

Use a fresh request ID to try both examples in one project. When waiting for data, bound the wait as in the [installed-wheel check](https://github.com/hyophyop/qmtl/blob/next/scripts/market_smoke.py). A two-path run saw 1,764 bytes, six selections, four duplicates and two older IDs. After unsubscribe and project restart we continued from the first two rows and read all 12 rows through the same digest. Another two-path run saw 1,029 bytes, four selections and three duplicates. Python and Rust reopened the same project in turn after unsubscribe. All four two-row Rust pages matched the contents, order and digest of the eight rows read by Python. The stopped request stayed disconnected.

## Observation boundaries and recovery

- Check the symbol and update ID from the [public stream](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md) alongside prices and quantities. The first successfully checked copy wins. A later copy cannot extend expiry. Quotes lacking source time cannot establish exchange event time or transit time. Trades and incremental depth have [independent channel cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_data.json) only. Live `trade` and `depth` requests and every-change requests for `bookTicker` are rejected.
- Sharing requires matching symbols, replica count, TTL and public read grant generation. Thresholds, committed positions and queues belong to each reader. Access is checked again. Revocation detaches the affected reader. A prior read grant cannot authorize a new query. Operators must check IP-wide limits across processes. Each project attempts at most 240 opens per 300 seconds. Capacity does not establish that a symbol is listed.
- A path retires when reading stops, before the close reply. Total disconnection holds input until a newer independent snapshot arrives. The queue limit of 256 preserves the range and count of actual omissions. In the [independent case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_receiver.json), the observer skips 47, 49 and 52 and recovers at 57. A content conflict or source session change cannot clear automatically. Prior decisions remain intact.
- The DAG owner uses SQLite WAL and FULL synchronization for separate selection and application commits. It processes up to 64 queued selections without waiting for more. Recovery after selection alone applies outstanding input with the original receipt and expiry. Recovery after application cannot decide again. Damage, missing rows or lost registration evidence raise `recovery_required`. Simultaneous loss of storage and independent evidence is outside the test.
- `market_history` returns `pick`, `apply` and `hold` rows. Pass `next` as the next `cursor` to continue to the same ordinal and digest. Reads never rerun the original race. Use `lookup` for current positions and `trace` for recent evidence. Full replay still scales with history length. In a temporary project with 60,000 committed rows, three 64-row service reads went from 766.8, 761.0 and 769.6ms to 1.10, 0.71 and 0.99ms at the same digest on one host. Full verification through `trace` took about 803ms.

### Checks after a storage failure

1. Inspect `state`, `hold` and `pending` per symbol in `lookup`. Calling `resume` or `unsubscribe` while a reader reports a failed write detaches only that reader and returns `recovery_required`, the symbol and the first uncertain position. An open end leaves the count unknown. Check the surviving rows with `market_history`.
2. After resolving the fault, request `resume` or `unsubscribe` again. Pending committed selections finish under the same execution artifact and current read grant. An original that never persisted cannot be reconstructed. On resumption wait for a new snapshot from the same source. An outstanding selection or damaged evidence prevents a successful stop.
3. The [storage and stop tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_market_host.py) apply 41 and stop after selecting 42. Even immediate unsubscribe after restart leaves the application order 41, 42. The [history tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_market_store.py) skip through 52. A subsequent disconnect, restart or permission change cannot make 47, 49 or 52 eligible again. The most recent hold reason and last omitted ID are independent.

## Eight simultaneous public paths

Following the [predeclared protocol](https://github.com/hyophyop/qmtl/blob/0f5012b40fef323ca530956c2b3e6ece93275b84/verification/m10-receiver/protocol.json), the 180-second capture ran from 04:59:40 to 05:02:40 UTC on 2026-12-27 after five seconds of warmup. The host used Darwin 25.5.0 arm64, ten logical CPUs, Python 3.11.18 and SQLite 3.55.0 without CPU affinity. The [raw capture](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/public.json.gz) has 113,616 frames and 16,619,496 application bytes. All eight paths saw all 14,202 events, with 8,128 BTCUSDT, 4,379 ETHUSDT and 1,695 SOLUSDT. There were no unmatched events, conflicts or disconnects. Availability outside this session is unknown.

Subtract the retained copy's receipt from path 1's receipt. Positive values mean earlier arrival. The earliest valid and retained receipts coincided here. They give 0 and −2μs respectively in synthetic Q41. Subsets preserve the original processing order and exclude higher-numbered paths. Times are in μs.

| Paths | Earlier receipts | Receipt gain p50 / p99 / p99.9 | Gain through validation p50 | Negative after validation |
| --- | ---: | ---: | ---: | ---: |
| 1 | 0 | 0 / 0 / 0 | −9 | 14,202 |
| 1~2 | 10,792 | 70 / 3,522 / 4,705 | 54 | 3,410 |
| 1~4 | 11,939 | 113 / 5,796 / 9,008 | 97 | 2,263 |
| 1~8 | 13,495 | 1,078 / 8,884 / 14,928 | 1,057 | 707 |

In the [per-path results](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/public.json) path 6 won 6,232 events. The result includes the effect of adding that particular path. The monotonic clock starts immediately after frame delivery to the process. The comparison cannot separate NIC, TLS or per-path processing costs.

## Receiver iterations

[Nine runs](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/iterations.json.gz) tested the initial implementation, a connection pool, column-ordered persistence, exact-byte parse reuse and a single writer. Two additional pairs ran in final, initial, initial, final order. Each run covered normal and burst on one and eight paths. The three intermediate candidates ran only once. We pool three runs each of the initial and final builds. Times are in ms. CPU and body bytes are totals over three runs.

| Load and paths | Record p50 | Record p99 | Over 5ms at record | Host CPU | Stored body bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Normal 1 | 3.247→2.440 | 10.828→14.665 | 117→71 / 600 | 739→483 | 240,639→131,439 |
| Normal 8 | 2.184→1.651 | 9.576→13.782 | 47→21 / 600 | 990→588 | 241,143→131,943 |
| Burst 1 | 14.851→9.068 | 48.078→24.836 | 272→273 / 420 | 310→202 | 168,366→91,926 |
| Burst 8 | 16.309→13.650 | 49.962→27.075 | 248→240 / 420 | 388→248 | 168,603→92,163 |

[Initial](https://github.com/hyophyop/qmtl/commit/fa21ccd0977c9a170936fa3080e9e2542f40439e) and [selected](https://github.com/hyophyop/qmtl/commit/32f63655) builds had identical receipt bytes and decision file sizes under matched conditions. Totals for normal single-path runs were 87,714 and 23,724 bytes respectively. Only storage omits repeated field names. Readers accept the earlier format. Exact-byte parse reuse across replicas still checks generation, session and order on every arrival. A single writer serializes only database updates and commit. We kept this design for lower CPU, smaller bodies and lower medians. Normal p99 and burst single-path deadline misses worsened. We keep these comparisons separate from the full matrix below.

## Processing trials and criteria

[Build cb3242c9](https://github.com/hyophyop/qmtl/commit/cb3242c9ba716613d22cde59273e9fbd22bf4da5) used the same host and tape with three orderings. From events common to all eight paths we took increasing IDs per symbol in round-robin order. Each copy retained its delay from earliest receipt, subject to FIFO per path. Connections were simulated. Parsing, selection and recording ran at the specified path count. The [original loads](replay.md) supplied 200 inputs at 50ms intervals and 80 simultaneous inputs followed by 60 at normal pacing. Disconnection used normal pacing without path 1 at zero-based indices 40–59 and without any path at 120–124. Reopened slots changed generation.

- Path orders were 1248, 8421 and 4182. Separate controls covered sharding, sharing for two readers and rotation against fixed paths. The skew trial put ETH at index 26, SOL at 53 and BTC in the other 78 positions of the first 80. Normal pacing resumed from each symbol's next ID.
- [Rotation correction](https://github.com/hyophyop/qmtl/blob/6b312f52579944ea6bad55a005b2ffb4baf6eb7d/verification/m10-receiver/replay-v2.json) was necessary because the first design included timestamps from unsubscribed paths in its scores and retired a path before seeing the first 40 pairs in a burst. We excluded the [old matrix](https://github.com/hyophyop/qmtl/tree/a66e8935/verification/m10-receiver) from adoption decisions. The new comparison used only paths 1 and 2. Median delays from the earlier receipt in each pair were 55 and 0μs. Path 1 retired once both had delivered their first 40. The earliest burst retirement was 3,647μs. Only new inputs after the designated third path's observed opening time of 321,745μs were eligible. This replay cannot predict future path quality.
- Each input's original due time is the common origin. We kept scheduling delay and timed actual receipt, selection, application, decision, commit and file write separately. TTL was one second and threshold one basis point. Every `spreadBps@1` decision went to an unbuffered file. We applied the [5ms criterion](replay.md) independently at decision completion and file write. Separate checks used 5ms from selection to application and one second to clear the burst after normal pacing resumed. Waiting includes durable selection. We withhold p99.9 below 10,000 observations per class.
- **Simulated commands are a separate cost control.** For reader A, at each available index divisible by 20, the decision file write triggered a fixed, previously admitted [M9](dispatch.md) synthetic X episode. It applied a quote, reserved, attempted a new command and wrote 331 bytes. The public quote granted no order authority or trading intent. The 5ms clock ran from original due time through final file write. No live order, fill or exchange response was involved.
- CPU includes host process threads and excludes the separate Haskell process. Timing includes recording and instrumentation. Setup and subsequent reconciliation are outside the window. Bytes are application payloads. Disk sizes and network traffic include other costs. Sequential runs on one host cannot eliminate scheduler, disk or unrelated load variation.

## Deadlines and path count

From 05:30:57 to 05:39:22 UTC on 2026-12-27, 22 conditions ran 66 times. `matrix.cohorts` in the [full results](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/observed.json) includes waits by symbol plus individual and cumulative stage times. Below are single-reader, one-group runs. Times are in ms. CPU and received bytes are totals over three runs. Different events can determine each p99.

| Load and paths | Receive / select / apply / decide p99 | Record p50 / p99 | Late records / required | Late waits | Command p99 | CPU | Received bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Normal 1 | 5.802 / 5.849 / 8.301 / 8.315 | 2.528 / 8.666 | 61 / 600 | 4 | 28.526 | 625 | 87,714 |
| Normal 2 | 4.987 / 5.045 / 6.991 / 7.006 | 1.981 / 9.883 | 36 / 600 | 6 | 19.708 | 519 | 175,428 |
| Normal 4 | 4.633 / 4.728 / 6.711 / 6.736 | 2.155 / 8.014 | 39 / 600 | 3 | 17.971 | 643 | 350,856 |
| Normal 8 | 2.891 / 3.020 / 6.474 / 6.504 | 1.662 / 7.443 | 10 / 600 | 5 | 16.132 | 613 | 701,712 |
| Burst 1 | 5.075 / 5.168 / 21.116 / 21.117 | 11.503 / 24.015 | 255 / 420 | 88 | 39.955 | 274 | 61,443 |
| Burst 2 | 5.200 / 5.469 / 13.485 / 13.485 | 12.004 / 22.234 | 255 / 420 | 150 | 43.952 | 263 | 122,886 |
| Burst 4 | 10.104 / 10.214 / 14.307 / 14.308 | 13.686 / 16.811 | 278 / 420 | 146 | 32.588 | 368 | 245,772 |
| Burst 8 | 4.499 / 4.506 / 68.093 / 68.096 | 9.753 / 73.572 | 229 / 420 | 211 | 90.422 | 322 | 491,544 |
| Disconnect 1 | 6.084 / 6.143 / 7.223 / 7.234 | 2.604 / 7.594 | 54 / 525 | 0 | 17.344 | 623 | 76,749 |
| Disconnect 2 | 5.397 / 5.444 / 6.202 / 6.224 | 2.053 / 6.806 | 25 / 585 | 3 | 16.266 | 498 | 162,267 |
| Disconnect 4 | 4.633 / 4.692 / 5.586 / 5.600 | 2.390 / 6.784 | 32 / 585 | 0 | 25.314 | 680 | 333,303 |
| Disconnect 8 | 2.136 / 2.335 / 4.176 / 4.191 | 1.720 / 5.118 | 6 / 585 | 0 | 13.786 | 788 | 675,375 |

- **Correctness** — Across all arms including sharding and sharing, 120 of 13,440 scheduled observations were unavailable due to disconnection. The remaining 13,320 were recorded once each. None were missing, repeated or expired. Unavailable observations fell from 75 on one path to 15 for each replicated configuration. The trial cannot establish continuity of every source change.
- **Queues** — Selection to application took over 5ms for 1,871 observations. All queues drained. All burst records completed within 23.597ms of resuming normal pacing. No trial exceeded the one-second recovery limit.
- **Deadlines** — 3,210 decisions and 3,535 recordings exceeded 5ms. Of 570 scheduled simulated commands, 15 were unavailable. All 555 eligible commands were written once and all were late. Even eight paths at normal load had ten late records. No configuration qualifies for a zero-miss deadline.
- **First divergence** — At index 0 in the first repetition of `matrix.comparisons.normal-1-2.first_new_late`, two paths received at 2,439μs, earlier than one path at 2,658μs. Application reversed the order at 4,526 versus 4,045μs and recording took 5,745 versus 4,369μs. The first reversal for burst on one and eight paths was index 3 in the first repetition. Eight paths received at 688μs and applied at 58,722μs. One path received at 2,812μs and applied at 5,078μs. This observation cannot apportion disk and scheduling costs.

## Sharding, sharing and rotation decisions

- **Sharding** — Moving four paths from one to three groups takes 4→12 connections with four copies per symbol. Burst recording misses fell from 278 to 256. Under BTC skew, both plans peaked at BTC 78, ETH 1 and SOL 1 in the queues. Maximum waits were 10.108→9.923, 2.568→3.494 and 4.418→3.132ms respectively. All three cleared the burst before the return to normal pacing. BTC record p99 rose from 15.583 to 20.116ms. Symbols still use the same host and storage. We default to the fewest groups that fit.
- **Sharing** — At normal load, two readers took 701,712→350,856 received bytes and 805→799ms of CPU. Of 1,200 required records across both readers, 65→75 were late. Burst bytes fell from 491,544 to 245,772. Late records fell from 530 to 517 while p99 rose from 24.825 to 26.127ms. We share compatible subscriptions to reduce duplicate reception. Timing guarantees require separate evidence.
- **Rotation** — Scoring and retirement took at most 57 and 39μs at normal and burst load. Maximum time without one slot was 321.902 and 321.955ms. Against two fixed paths, median paired recording gains were −44μs at normal load and +90μs during bursts. Normal misses went from 36 to 23 and burst misses from 255 to 267. Simulated commands were late in both. We keep fixed paths and leave automatic rotation disabled.
- **Path count** — At normal load eight paths recorded 470 of 600 events earlier than a single path and 130 later. During bursts eight paths reduced the median while p99 rose from 24.015 to 73.572ms. The choice depends on the objective even in the same environment. Start with the default single path. Specify more when median latency or availability during disconnection warrants the extra reception cost under the intended load.

## Checking installations and earlier archives

[New installation verification](https://github.com/hyophyop/qmtl/issues/2174) follows the [product review](product.md). Archived format 1 requires only the installation checks of that release. Format 2 also requires the following results and fingerprints of both valuation and receiver fixtures and both installed market examples. A missing or repeated combination fails verification.

- Run Python and Rust locally and over a connection. Distinguish the replay position X 42 from the valuation position X 60. Compare the valuation source and balances with the [independent valuation case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/campaign_consistency.json).
- Add a connection from the portable Python client without service modules to those four combinations. Each exercises six plans with 1, 1, 4, 1, 1 and 12 requested paths. Check the logical graphs, active counts, stop results and ownership of the existing services after the session closes. This test never subscribes to a public feed.

The [installation archive](https://github.com/hyophyop/qmtl/tree/next/verification/m10-receiver/installation) for [3e83e22f](https://github.com/hyophyop/qmtl/commit/3e83e22f99e8408ed749f298aee25e6395198119) contains 80 stage records and two first runs. Verification covered four installation combinations and eight campaign combinations, including recovery and transfer of ownership, with no external orders.

Capture a separate archive from a clean commit. Keep the format 1 observations unchanged and the timings from different versions separate.

```sh
uv run --locked python -m scripts.product_trial verify verification/m7-product
uv run --locked python -m scripts.product_trial verify verification/m10-receiver/installation
trial="$(mktemp -d)"
uv run --locked python -m scripts.product_trial capture "$trial/current"
uv run --locked python -m scripts.product_trial verify "$trial/current"
```

## Recheck after the recovery fix

The [recovery revision](https://github.com/hyophyop/qmtl/commit/c6c5046e3aaf90ecfd087eae2c30d91fbdb1d988) ran all 22 conditions three times with the same public input and rotation rule. [concurrent](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/concurrent.json.gz) overlapped another build on the host. [confirmation](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/confirmation.json.gz) ran after that build ended. The earlier `matrix` stays separate. Times are UTC on 2026-12-27.

| Run and time | Late queue | Late decision | Late record | Late mock commands / 555 | Longest recovery ms | Normal record p50 ms 1 / 8 paths | Burst record p99 ms 1 / 8 paths |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `matrix` 05:30:57–05:39:22 | 1,871 | 3,210 | 3,535 | 555 | 23.597 | 2.528 / 1.662 | 24.015 / 73.572 |
| `concurrent` 06:00:13–06:08:40 | 2,025 | 3,505 | 3,845 | 555 | 246.636 | 2.933 / 1.717 | 296.599 / 33.444 |
| `confirmation` 06:12:50–06:21:14 | 2,012 | 3,903 | 4,358 | 555 | 0.000 | 3.307 / 2.590 | 16.147 / 18.725 |

In each run, disconnection made 120 of 13,440 scheduled observations unavailable. There were zero omissions, duplicates or expiries among the 13,320 required observations. All queues drained within the one-second recovery criterion. Every configuration missed some recording deadlines. Uncontrolled background load and unpinned CPUs preclude attributing run-to-run differences to one code change.

With the concurrent build, index 77 of the second single-path burst arrived at 4.634ms and was selected at 4.641ms. Application took place at 190.904ms, decision at 190.905ms, commit at 271.700ms and recording at 296.636ms. The longest interval was 186.263ms from selection to application. The first and third repetitions had maxima of 14.891ms and 14.849ms. After the other build ended, index 77 of the same repetition was selected at 4.585ms, applied at 12.710ms and recorded at 14.426ms.

[SDK validation](https://github.com/hyophyop/qmtl/commit/23e099657315a69262b93a94cd7ddf0f3bb0a7d9) checks the observation against its own group, the expiry policy, current access version and history rows. Both SDKs reject an observation assigned to an inactive group or an empty application row. After stopping two public paths the installed clients reread the same eight rows for four quotes. The processing trials exclude SDK queries.

## Reproduction and limits

In the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) the first check compares the preserved inputs with the [expected summary](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/observed.json). `market_paging` remeasures three pages and full reads at the same 60,000 rows and digest. The test suite checks lifecycle, channels, access, storage damage and altered results. The last creates a fresh [processing recording](https://github.com/hyophyop/qmtl/blob/next/verification/m10-receiver/processing.json.gz) in a temporary directory. The event sequence and deadline checks are reproducible. Actual durations depend on the environment.

```bash
cabal build all
export PYTHONPATH="$PWD/python"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m scripts.market_report
uv run --locked python -m scripts.market_paging
uv run --locked python -m pytest -W error tests/runtime/test_market_*.py
trial_dir="$(mktemp -d)"
uv run --locked python -m scripts.market_trial verification/m10-receiver/public.json.gz "$trial_dir/processing.json.gz" --mode matrix
cp verification/m10-receiver/iterations.json.gz verification/m10-receiver/public.json.gz verification/m10-receiver/public.json "$trial_dir/"
uv run --locked python -m scripts.market_report --folder "$trial_dir" --write
```

Run `uv run --locked python -m scripts.market_capture "$trial_dir/public.json.gz"` only for a separate public network experiment. New collections are different samples. For the installed test use `python -I /path/to/scripts/market_smoke.py --rust /path/to/qmtl-market` outside the checkout with the research wheel's Python. CI needs neither live market data nor real orders.
