# Measuring and reducing route overhead

This plan tests the [path design](../architecture/network.md). The techniques below are candidates. Numbers are test conditions unless indicated otherwise. Check [implementation evidence](../architecture/implementation_traceability.md) for support.

See [M11 replay results](network_measurements.md) for first deadline crossings, path recovery and adoption decisions. See [M12 mock sending](send_paths.md) for cancellation and replacement bursts, warm-up and lost replies. See [M13 channel and path comparisons](path_experiments.md) for synthetic decisions and unmeasured scope.

## Isolate three costs

Alternate the order of **off, observe only and apply** runs with the same strategy, inputs, host and durability. Keep mandatory logs and common instrumentation on throughout. Off should have no dedicated workers, buffers, requests or per-event candidate calculations. Compare a build without the feature if disabled code might itself add overhead.

| Comparison | Cost to measure |
| --- | --- |
| Observe only − off | Pick a candidate without changing routes. Measure copying, sample retention, scoring, timers and diagnostics. |
| Apply − observe only | Measure actual connection, replacement, warmup and send effects. Mark this comparison unmeasured with a reason if observation alone is impossible. |
| Apply − off | Pair final outcomes directly on the same inputs. Include preparation, failure, retries and rollback, counting each cost once. Never sum stage p99s from different events. |

Cap sample counts, memory, update frequency, CPU time and extra requests per plan for statistics and background work. When behind, retain only the newest pending candidate and discard expired results. Preserve mandatory records independently. Leave optional tasks off when their budgets cannot be enforced.

## Where did the time go?

- Trace a common scheduled start through message completion, validation and selection, consumer wait, application, decision, reservation and final checks, commit, first and last write and mock peer body receipt. Measure local intervals on a monotonic clock and record cross-host clock uncertainty. Leave unmeasured intervals blank.
- For each [action deadline](replay.md), distinguish the first cumulative crossing from that stage’s own duration. When application lags selection, isolate queueing, worker wakeup, write lock and selection commit. Separate ledger wait, computation, storage, recheck and commit before dispatch. Retain the durability, revocation and recovery guarantees of the [M9 comparison](dispatch.md).
- Separate normal, simultaneous burst, symbol skew and disconnect scenarios in [replay](replay.md). Report scheduled, unavailable, required, missing, duplicate, expired and unfinished counts per market, consumer and action. Include p50, p99, p99.9 with enough samples, deadline misses, peak queue, longest wait and recovery time. Retain unsuccessful requests in the assessment.
- Alongside elapsed time, report CPU per raw input, logical event and command, allocations, copied bytes, lock wait, peak memory, storage and network bytes, connection, control and query counts and total resource use. Separate preparation, idle upkeep and transitions with their frequencies.

## Paths and connection management

| Technique | How to reduce overhead | Regressions and stop conditions |
| --- | --- | --- |
| Replicas, sharding and sharing | Avoid remote calls per quote. Reuse validation for identical bytes only in matching scopes. Check generation and order each time. Bound queues per consumer. | Separate fixed-record subset gains from actual load on 1, 2, 4 and 8 paths. Include 6 in Tokyo. Reconsider sharing if a slow reader causes other readers to miss deadlines. |
| E1 Healthy rotation | Estimate loss from removing one route over bounded windows of subscribed paths. Require enough samples, space out replacements and prioritize mandatory recovery. | Compare fixed and random choices. Disable rotation if gains cannot cover gaps during preparation and overlap costs. |
| E2 Subset selection | Cap combinations and compute time. Choosing 6 of 8 gives 28 subsets, or 21 with a required path. Freeze statistics in an earlier window and evaluate on a later one. | Exclude unsubscribed paths and future arrivals. Keep the fixed plan if actual shrinkage fails to beat equally constrained random choices or leaves insufficient exploration headroom. |
| E3 Warmup | Reserve separate capacity for new orders and cancellations. Compare 0, 1, 2 and 4 permitted reads per pool at session start and market changes. Never delay eligible sends for warmup. | Separate socket reuse, first new order, first cancellation and last arrival for 3- and 10-level refreshes. Stop if idle or recovery cost or urgent cancellation delay exceeds budget. |
| E4 Send path selection | Update path summaries on responses and termination. Compare bounded candidates without sorting all pools per command. | Vary pool isolation, warmup and scoring independently. Restore default assignment on concentration, leaked in-flight counts or starvation during delays, stalled bodies and aborts. |
| E5 Channel and format | Decode twice only in isolated trials. Establish correspondence for source IDs, prices, quantities, depth and time first. | Count unmatched events and the first signal divergence for Binance JSON versus SBE and Predict top versus full book. Require matching observation contracts for substitution. |
| E6 Address selection | Preserve official hostnames and TLS validation. Respect DNS and score expiry. Evaluate only on reconnect and separate quote and order statistics. | Compare default resolution. Keep defaults when only connection setup improves and the first valid copy or body receipt sees no gain. |
| E7 Host tuning | Vary core placement, power saving, interrupts and polling independently. Price dedicated cores and idle CPU. | Repeat on other hosts and time periods. Compare effective settings, packet loss, jitter and cost. Restore prior settings and remeasure. |

### Independent M13 decision examples

The prefix must contain only subscribed, validated observations available at decision time in the [path inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/path_experiments.json). For each subset containing every required path sum the earliest delays across events. Break ties in path number order. The increase after removing one path is its contribution. Freeze the selection before charging misses, preparation and overlap once in the separate suffix. This calculation cannot establish the effect of changing physical connection counts.

Usage and remaining budgets in the replacement example precede the candidate charge. Allocate this headroom once under the same plan and generations. Stop for pending required recovery or expired evidence. The incumbent must remain available until subscription and the first valid copy are confirmed. Address candidates require the same host and role, TLS verification, current DNS and scores, attempt headroom and improvement in first valid arrival. [This scope](../roadmap.md#m13) ends at functional verification. Unmeasured path counts, hosts and techniques must remain ineligible for automatic application.

## Candidates after locating a bottleneck

Each row is an independent experiment. Skip unsupported environments. Isolate host packet-processing delay before considering kernel bypass or dedicated hardware. Require the same authentication, ordering and recovery as the ordinary socket control.

| Technique | How to limit added cost | Comparison and rollback signals |
| --- | --- | --- |
| N01 Address family racing (`Happy Eyeballs`) | Delay the secondary attempt and subscribe only on the winner. | Recovery p99, exhausted connection budget |
| N02 TCP send timeout (`TCP_USER_TIMEOUT`) | Adjust failure detection only for connections with unacknowledged sends. | Removal time, false termination of healthy connections |
| N03 Unsent backlog threshold (`TCP_NOTSENT_LOWAT`) | Reduce write notifications on busy paths and preserve active commands. | Partial writes, cancellation delay or starvation |
| N04 TLS record sizing | Exclude single-record requests from split trials. | More records, slower body completion |
| N05 Kernel TLS transmit (`kTLS`) | Enable only for verified combinations and confirm activation. | CPU and send p99, key update or shutdown failure |
| N06 Receive buffer (`SO_RCVBUF`) | Compare automatic tuning with bounded sizes. | Oldest quote age, expiry or slower recovery |
| N07 Receive coalescing (`GRO`) | Vary only coalescing at equal interrupt settings. | CPU per packet, throughput or first valid copy regression |
| N08 Multishot receive (`io_uring`) | Bound provided buffers and reconstruct fragments in order. | Completion counts, pool exhaustion or framing error |
| N09 Kernel send timestamps (`SO_TIMESTAMPING`) | Sample commands and read separately. | Ambiguous byte attribution or instrumentation overrun |
| N10 Queue wakeups (`eventfd`) | Signal on empty-to-nonempty and recheck before sleeping. | Wakeups and first service time, any lost wakeup |
| N11 Local sockets (`AF_UNIX`) | Compare same-host delivery with loopback. | Copies and round trip, truncation or failed credential checks |
| N12 Absolute timers (`timerfd`) | Arm for the next expiry to reduce scans. | Wakeups, expiry error or reordered simultaneous events |
| N13 Event loop (`uvloop`) | Change only the receiver process and preserve the caller’s loop. | Callback wait p99 or tasks left after shutdown |
| N14 Cyclic collection (`Python GC`) | Isolate tuning to pauses that coincide with delays. | Sustained memory growth or long pauses |
| N15 WAL checkpoints (`SQLite`) | Preserve commit guarantees and compare scheduling in spare time. | Commit p99, log growth or recovery time |
| N16 Vector JSON parsing (`SIMD`) | Use the same frames and count cross-language copies. | Parse cost, divergence on duplicate keys, large IDs or rejection reasons |
| N17 Integer ticks and lots | Pin unit revisions and convert only exactly representable values. | Conversion cost, overflow or rounding differences |
| N18 False sharing | Separate only writes with observed contention. | Cross-core transfers, memory growth due to padding |
| N19 Hot fields | Tie frequently read values and descriptions to one revision. | Cache misses, extra indirection or mixed revisions |
| N20 Profile-guided optimization (`PGO`) | Compare each target CPU on load from a different period than training. | Binary size, delayed rare failures or changed decisions |

## Adoption and rollback

Use the eligibility and cost rules for [placement](../architecture/placement.md). Check invariants, consumer deadlines and allowed miss rates, recovery and budgets first. For combined techniques remove one at a time and repeat. Limit automatic application to verified builds, loads, environments and evidence lifetimes. After rollback check reconciliation of pending commands and resource release.

**When the observation baseline reverses the result** · Costs in two matched windows rise from 100 and 100 when off to 103 and 104 with statistics. Using those statistics to change routes costs 101 and 102. The route saves 2 in each window but still costs 1 and 2 more than off. With equal service and a resource-saving objective, leave it off.

The [synthetic case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/network_paths.json) considers resource savings with an eligible baseline. A minimum saving of 3 units across two windows over a horizon of 4 windows leaves zero after 9 for preparation and switching and 3 for margin. Keep the current plan. Reducing preparation and switching to 8 yields 1. A mandatory deadline miss still disqualifies it. These figures are illustrative.
