# Event replay and execution plan performance

Submit the strategy as authored once in the [SDK](../architecture/sdk.md). **Does every required event lead to the right decision? Can the plan sustain the load? Does it meet each consumer’s deadline?** Judge each question separately. Read this test design alongside the [measured scope by stage](progress.md).

## Two submissions and mode equivalence

Author the [D1 first-run fixture](../contracts/first_run.md) once per SDK in Python and Rust. Judge both local results and recovery first. To qualify [both execution modes](../architecture/architecture.md), compare all four combinations against independent expectations using the same submissions. Record unsupported and untested cases with reasons and exclude them from successes.

- On a clean installation count externally managed services, live credentials and manual strategy rewrites required from the user. The default example targets 0 for each. Record preparation time, acceptance and grant application for both requests, time to first readable history, subscription readiness, first complete mean and result location.
- Compare stream versions, selected events and order, duplicates, gaps, window results and failure semantics. Addresses, process IDs and elapsed time can differ. Judge deadlines independently. Test retries, restarts on either side of handoff, storage outage and recovery, invalid grants, preservation of external services and blocked real orders.
- In [TagQuery](../architecture/computation.md), give X both `demo` and `quote` and Y only `quote`. With multiple inputs allowed, expect X and Y for `any` and only X for `all`. Y reaching `all` immediately after an `any` update fails even if a later lookup repairs the set.
- Replace Y with Z carrying both tags. Both multi-input queries following membership now see X and Z. With `all` and `expect="one"`, a fixed subscription continues reading only the authorized X. A following subscription pauses on ambiguity. Restart just before and just after the transition to compare membership, positions and windows. In a separate trial revoke access to X and verify that even fixed delivery stops.
- Give a consumer with read access only to a published feature a cached result from a different build. Even with source data present, expect zero independent computations if either source read or recomputation permission is missing. Continue from an authorized publication or hold with a reason. Compare independent computation only in the control with both permissions.

**Limits of independent checks.** Injecting a multi-tag notification directly at the update handler after HTTP and gRPC lookup in the earlier Python implementation exposed Y to `all`. Full broker delivery was untested. A separate temporary QuestDB 9.4.3 SQL trial with a simulated in-memory subscription wrote 21 rows including an identical retry of 13 and read 20 rows. It checked the first-run contiguous positions, overlap and window counts. Assess subsequent end-to-end SDK tests and actual throughput separately from these independent trials.

### Distinguishing recovery scopes on the same service path

Create a project from the installable package and both language guides. Record time to the first mean and to the first error diagnosis separately, along with manual configuration and tool counts. For each combination list actions, rejections and recoveries actually exercised and reasons for omissions. Mock trials cannot qualify the real path.

| Environment and fault injection | Evidence to compare |
| --- | --- |
| Open two sessions and repeat startup cancellation, port collisions, dependency failures and restarts | Preserve the other session's endpoints, grants, caches, subscriptions and background work and the caller's loop. Leaked temporary resources or shutdown of external services fail the trial. |
| Lose the [receipt](../contracts/core_loop.md) for a subscription already fixed to X. Add Z to the catalog and retry the same request | Resume the same run at X's applied position with zero new subscriptions. Reject changed content under that ID. Stop delivery on revocation of X read access and hide prior results if lookup rights are also lost. |
| Run the same fixture with production storage and delivery on one host. Interrupt before and after writes, delivery and application | Pin versions, addresses, startup order, owners and storage locations. Reconcile restored views, contiguous positions and obligations with primary records. Compare startup and storage costs with the default example. This is a separate test environment. |
| Inject authentication failure and reconnect to external services | Diagnose without local fallback. Preserve external data and processes after disconnect. |
| Exercise partitions, handoff, mixed versions, schema migration, rollback and backup restoration across hosts | Fence prior generations of production, dispatch and limit ownership. Reconcile contiguous positions and unresolved obligations and recheck current grants. Hold affected actions under uncertain ownership. Report recovery time and untested scope per fault. |

Reuse the two-world case below for partial fill application and limit contention. A passing single-host trial provides no evidence for multi-host handoff.

## Which fills are admissible?

| Purpose | Handling order O8 and fill F8 |
| --- | --- |
| Recorded operational replay | Pin original starting state and receipt and application history of O8 and F8. Apply duplicate F8 only once. |
| Simulation of a changed strategy | With no inherited open orders and no O8, do not inject historical F8. Recalculate new orders with experiment-specific IDs and fill, fee and latency assumptions. Without evidence, compare only decisions and commands and hold promotions that depend on fill performance. |
| Actual account reconciliation | Preserve external F8 even if the current strategy does not recognize O8. Establish the original order and attribution in the [account ledger](../architecture/portfolio.md). |

Record purpose, run ID, initial obligations, model versions and fill provenance. The injection trials below assess behavior and performance.

### Strategy trial after the first analysis

Use synthetic inputs separate from the [first run](../contracts/first_run.md) to check [B1](../architecture/sdk.md) from decision to simulated fill. Start with 60 valid finalized minute bars, width 12 ticks, inventory 1, no open orders and a quote lifetime of 100ms. Required grants and limits are valid. Apply Q41 through Q60 every 50ms from 0 to 950ms, holding ask at 9 ticks and bid at 4.

| Variant | Independent expectation |
| --- | --- |
| Default threshold 5 ticks. Record O8 immediately on Q41, inject full fill F8 of 1 at 10ms and repeat the notice at 15ms | The first second has 20 quote decisions, 1 fill decision, 1 new order recorded and 1 inventory update to 2. Extending through 1,050ms fires only the final timer once. No cancellation targets the filled slot. |
| Simulate a threshold of 6 ticks | First difference at Q41. New orders and associated fills are both 0. Inventory stays at 1. Exclude F8 from the original record. |
| Separate run missing a required bar | Report `unavailable` with the missing position. Distinguish this from an empty quote set on valid inputs. |

This example checks input order and decisions. Immediate recording of O8 is a test assumption. Also record the time and number of tools users need to find the first difference and the cause of unavailability.

## Conditions to fix before replay

- Sharing trials use the quote-aware variant of A and strategy B with the same market feature in world W. C replays an earlier history. If C sees later observations, isolation has failed. Fix the graph, build, plan and policy versions, input fingerprint, opening ledger, available limit and random seed.
- Specify the host and resource limits, clock resolution, market and strategy counts, arrival rate, measurement window, repetitions, run order, warmup and observation time after input stops. Pair otherwise identical runs and alternate their order.
- Register required events, permitted aggregation, deadline start and end, allowed miss rate, queue wait limit, normal load range and recovery limit per consumer. When a budget is missing, report measurements and defer the support decision.
- Freeze [independent expectations](assurance.md) first. Test a recording adapter and an isolated local socket receiver separately. Send no external orders. Inject responses and fills as separate inputs.

### Fixed synthetic workload

The [load and predeclared criteria](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_load.json) apply to the B1 experiment. Run 200 regular arrivals at 50ms, a separate control of 20 at one second and 80 simultaneous inputs followed by 60 regular arrivals. Preserve initial receipt times under backlog. When the capacity of 64 is reached, resume without loss from the original position or hold the affected operation. Check whether pending required inputs drain within one second of the return to normal arrivals.

Synthetic internal limits are 5ms for a single decision, new order, cancellation, amendment, hedge, conflict or rejection, 8ms for replacement and 5ms for queue residence. No misses are allowed. Keep stage deadlines separate. These numbers provide no evidence about external effect deadlines. Show p99.9 starting at 10,000 completions per class. Report delay injection and regular load separately. Use the ceiling of one quarter of the sample count for the 16-window arithmetic control. For switches use the lower 20% in the [placement comparison](../architecture/placement.md). Record switching cost and the realized result after switching.

The separate synthetic [account action control](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/account_actions.json) includes the process recovery record. Replay each of four paths serially 128 times per recording file and local socket. Replacement starts at receipt of the changed quote and ends at completion of the new command. Limit 6 requires final cancellation before issuance. Limit 9 covers both obligations at once. Report one additional fill twice. Measure the hedge from fill notice until the complementary Y order completes its write. In the withdrawal case, revoke after reserving Y, refuse its write and release only a proven unsent reservation. External time is synthetic. Keep the existing per-action budgets. A version conflict and its current-version recheck are two stages of one decision.

Retain the original full-durability trial. In an additional comparison only the [SQLite synchronization setting](https://www.sqlite.org/pragma.html#pragma_synchronous) changes. Repeat the forward and reverse pairs for 32 cycles. The explicit `process_wal` option applies solely to interruption of the sender process on a surviving host. It excludes OS crashes, power loss and host loss. The default remains `full`. The owner must reject a different setting when reopening a journal and must not automatically reduce required fault coverage. Each path must independently meet the record, duplicate prevention and timing conditions.

### Time budgets by action

| Action | Internal start | External outcome to check separately |
| --- | --- | --- |
| New | Trigger receipt | Arrival, activation and fill |
| Cancel | Receipt of withdrawal trigger or scheduled timer expiry | Further fills and time exposed until effective cancellation |
| Amend or replace | Receipt of the event requiring change | Remaining risk on the old order and when new terms take effect |
| Hedge after a fill | Receipt of fill notice | Original fill to notification, unhedged quantity and duration |

From each start, measure recorder acceptance and local socket write completion of the last required command separately. Given an external effect deadline, cap internal time at **time remaining at the start − outstanding outbound and venue budgets − safety margin**. Never subtract elapsed stages twice. A synthetic 5ms remaining with 3ms external and 1ms margin leaves 1ms inside. Exclude that placement under those conditions if the cap is zero or negative. With no external evidence, report internal measurements only. Check strategy deadlines and [authorization expiry](../architecture/execution.md) independently.

Vary input, queue, computation, outbound, venue and fill notification delays individually, then replay combinations observed for the same events. Do not sum stage p99s to estimate end-to-end p99. Record clock conversion evidence and error bounds. Keep unknown external effect times unmeasured even when a reply was received.

## Execution path for a single B1 submission

Use the same submission of [stateful strategy B1](../architecture/sdk.md) in every comparison. Quotes, fills and timers may trigger different decision counts. Fix independent expectations for application and whether a decision should occur for each event.

| Stage | Work to fix or perform | Measurement boundaries |
| --- | --- | --- |
| Submission and preparation | Check named ports, pin operation order per trigger, affected operations, state slots and artifacts. Populate 60 bars and restore last quote, timer and ledger before warmup. | Time and memory for parsing, transformation, build, backfill, restoration and warmup. Separate cold starts and reuse. |
| Receipt and application | Venue executors check quote and fill order and duplicates. The strategy instance verifies ledger and order updates and freezes authorized views and input positions in trigger order including timers. | Positions, times and bytes copied at receipt, enqueue, dequeue, application and input freeze |
| Decision | Evaluate intent and renew the timer on every new quote, even at unchanged prices. Reuse the bar range only while all 60 versions match. Fills update inventory dependents. Expiry updates quote validity and withdrawal decisions. | Calls and waits for shared results, actual value completion, state revision, decision completion and deadline |
| Proposal and dispatch | Link commands and prerequisites for new orders, cancellations, amendments and replacements to the [dispatch sequence](../architecture/execution.md). | Reservation request, commit, conflict and recomputation, encoding and recovery record wait, final check and consumption, recovery guarantee, first byte and send completion |

Compare a full graph evaluation on every trigger with incremental evaluation of affected dependencies, using identical inputs and builds. Inject corrected bars, restored state and simultaneous timers and fills. Compare selected versions, private state, decisions and rejection reasons. Use the [observation contract](../architecture/time.md) for Q41. Under delayed computation distinguish changed inputs from a missed deadline alone.

### Local state and account reservations

Local owners manage market quotes, order slots and private strategy state. Measure baseline cost on an independent account with a local ledger. This path needs separate qualification for shared accounts. Compare the following under the same shared load.

- **Central reservation** uses one owner to check and commit conflicting account resources. Include remote round trips, queueing, version conflicts and retries.
- **Delegated budget** charges the entire allocation to the parent limit up front. The executor commits locally only within delegated scope, generation and expiry. Measure replenishment waits, unused capacity and return reconciliation. Never reassign unresolved obligations of a prior generation after failure.

Inject two markets contending for the last available capacity and a [joint order with only B revoked](../architecture/execution.md). Use separate orders as the control. Check reservations, attribution, available capacity, priority loss and commands at each transition. Any limit violation disqualifies the path.

The [shared limit comparison](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/delegation.json) allocates 128 trials to each ordering. Independent accounts have five units each. Both shared paths have five in total. Requests start at the same version. The central owner must recheck the conflicting second request at the new version. Under delegation, request only the shortfall. Another holder's unspent line cannot be moved unilaterally. A reservation does not send an order. Expiry or revocation blocks new use. The parent can reassign unused capacity only after reconciling pending orders, sealing the local log and accepting the return. Interleave first and next generation requests.

### Haskell execution and send completion

Work needed by a consumer may remain after a Haskell function returns. Mark where required state fields, intents and values for serialization are actually evaluated. Attribute deferred work to both the originating event and the stage where its cost appears. Separate runs with explicit evaluation boundaries from operational settings. Record build and runtime configuration, allocated bytes, retained memory, GC pause counts and durations, and overlap with latency samples.

If the SDK participates only at submission, expect zero language crossings per event. For other paths measure actual call counts, bytes converted and copied, serialization and decoding, worker wait and return. End recording latency when the recorder accepts the complete command. End socket latency when the local socket accepts the last byte, including partial writes and waits for writability. Mark durable storage, peer receipt, venue responses and fills unmeasured unless separately observed.

## Reconcile receipt and application first

Use the regular ingress path under the [time and ordering rules](../architecture/time.md). The sender never waits for prior processing to finish. Retain scheduled and actual injection times to identify intervals where sender lag reduced the offered load.

| Input | Expected behavior or fault to detect |
| --- | --- |
| One stream of 20 distinct quotes spaced 50 ms apart from a whole-second boundary | For per-quote decisions, apply each of the 20 consecutive sequences within that second once and decide once for each. Expect zero false gaps. |
| The same quotes at 1000 ms intervals | Apply the same preservation criteria. Use separate expectations for freshness and decisions that depend on elapsed time. |
| Missing, duplicate and out-of-order sequences and two events with equal timestamps | Distinguish the first gap from duplicates. Restore order without duplicating effects and check the evidence for resumption. |
| Closed-bar aggregation and consumers requiring only the latest complete snapshot | Map each explicitly permitted aggregation or coalescing operation to its input range and representative output. Never silently combine incremental quotes, fills, cancellations or authorization changes. |
| [D3](../architecture/time.md) at 10:01:02 with a delayed 10:01 bar | The default is unavailable. An explicit 62 s fallback selects the 10:00 bar. Later application of the 10:01 bar cannot change past decisions. |
| [D4](../contracts/core_loop.md) institutional author attempts self-approval after evaluation and simulation | Reject new live exposure. Even after independent approval, block orders on an account outside scope. |
| [D5](../architecture/execution.md) revocation committed at 3, applied at 7, expiry at 6 | Synthetic times on one clock. A control meeting the gap bound and all other conditions can send at 4 but must block at 6. Move application to 5 and block immediately upon application. |
| Immediate blocking at commit or a partition | The immediate policy also blocks at 4 following commit at 3. Hold new exposure if the gap is unspecified or a partition precludes enforcing its bound. Reconcile possibly sent orders and their reservations. |

50 ms is the interarrival time of one stream. The 20-event case is a short preservation check. Measure capacity under sustained normal load, recorded arrivals retaining their intervals, short bursts followed by normal traffic and concurrent markets and strategies. If recordings are unavailable, limit conclusions to synthetic loads.

### Direct best quotes versus depth

Inject both channels separately for the same markets and period at recorded spacing. Preserve file fingerprints, collector clock, precision, sequence availability, tie order and row counts per fixed UTC 1ms bin. On the [per-event path](../architecture/time.md), check every tied price or size change. If cross-market ordering is unavailable, use [M’s two application orders](../architecture/sdk.md) only as synthetic controls.

[Original digests and controls](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_channels.json) cover book-derived `quotes` and direct `book_ticker`. Separately count endpoints displaying both initial or better prices and the subset after an interruption. Without source sequence numbers, preserve file order within each venue.

**Aggregation sensitivity** — The [Tardis](https://docs.tardis.dev/downloadable-csv-files/data-types) Binance Futures and Bybit BTCUSDT sample for 2026-12-01 UTC reached 460 Binance `book_ticker` rows in one 1ms bin. For spread analysis, select one row per venue at each collector timestamp. Count uninterrupted intervals by direction with both ages below 100ms, relevant sizes of at least 0.01 BTC on both legs and `sell_bid / buy_ask > 1.0005`. Count survival when duration exceeds the delay.

| Channel and representative row | Survived 1ms | Survived 5ms |
| --- | ---: | ---: |
| `quotes` last | 87/91 | 73/91 |
| `book_ticker` last | 150/246 | 80/246 |
| `book_ticker` first | 157/245 | 83/245 |

Denominators differ by row. On July 1 with the same last-row `book_ticker` rule, including the two intervals ending at exactly 50μs yields 388/485 and excluding them gives 386/485. Distinguish continuous survival, reappearance of both starting prices or better after a break, fills and net performance. This sample establishes neither an engine deadline nor performance.

## Locating the first divergence

For each input identifier and consumer, connect scheduling → injection → receipt → application → decision → command → recording completion. If two consumers receive one shared computation, trace both deliveries. If one decision emits multiple commands, retain each command’s cause and order.

1. Reconcile scheduled originals with actual injection and receipt. Separate redelivery counts from logical event counts. Keep losses and pending events at measurement end in the original denominator.
2. After application, classify each decision as no order, rejection with reason or commands to emit. Record permitted coalescing and deduplication separately. Distinguish a skipped decision from a decision that no order was needed.
3. Compare each path against independent expectations from identical initial state and application order. At the first divergence record the input, prior state, expected and observed next states, commands, rejection reason and rule identifier. Preserve the shortest input segment needed to reproduce it.

### Recovery trial for two worlds sharing one account

Two worlds share the [execution and reservation](../architecture/execution.md) example's unit cost of 1 and limit of 6. W1 reserves 4 and loses the response just after sending. Restart the executor and suspend only W1's authority to create exposure. Identify the original order and request cancellation under a separate grant. Approving W2's request for 5 on a cancellation request alone is the first failure.

- Apply W1's late fill of 1 and its duplicate notice. Expect 1 used, 3 still reserved and 2 available. Keep W2 on hold.
- Only external confirmation of a cumulative fill of 1 and final cancellation of the rest makes 5 available. Recheck W2's current grant and deadline. Do not issue in the expired variant.
- If confirmation fails, preserve the obligation and hand it to an operator. Trace the author, approver, operator, applied generation, unresolved orders and grounds for resumption using per-world run IDs and the shared account’s order and fill IDs in [approval and suspension records](../contracts/core_loop.md) and [account reconciliation](../architecture/portfolio.md).

### Failures at the send boundary

- Stall recovery preparation after reservation. Inject quote invalidation, applied revocation, expiry and owner handoff separately. Expect zero sends and zero authorization consumption after resumption. The unchanged control sends once.
- Interrupt after consumption before the first byte, after a partial write and after simulated acceptance before reply. Without proof of non-transmission, the recovering owner must keep the reservation and avoid reissue until reconciliation by the same ID. Inject process crash and host loss separately. For host loss, recover without the lost host’s records.
- Inject duplicate fills, reversed batch replies and cancellation restrictions into the [pending amendment case](../architecture/execution.md). Check 4 filled and 6 remaining after rejection and release of the remaining reservation after final cancellation. Test coexistence of old and new orders separately.

## Measuring cost and latency by placement

| Path | Comparison |
| --- | --- |
| Receipt and application only | Measure input overhead. Exclude this path from strategy equivalence checks. |
| Direct invocation of the same computation artifact | Establish the reference for framework overhead. |
| Independent computation per consumer after SDK submission | Establish the baseline for running the strategy as authored without manual reimplementation. |
| Shared computation on one host and shared computation across hosts | Separate compute savings from delivery and coordination costs. Inject producer replacement and subscriber departure. |

Vary one factor per comparison. Match build and computation scope across direct and SDK paths first. Only at necessary handoffs compare a bounded STM queue and a single-producer ring (Disruptor style). Add same-host IPC and remote delivery when isolation requires them. No queue or transport has been selected.

Record target GHC, runtime, CPU affinity and architecture including ARM. For rings, verify publication after slot writes, reuse after readers finish, saturation across wraparound and interruption by asynchronous exceptions.

Test [consumer isolation](../architecture/placement.md) by stalling one required subscriber and optional telemetry separately. Compare read positions, blocking scope, progress of cancellations and queries and gaps after restart.

Test producer failure separately. After applying through 41, deliver new-generation 43, old-generation 42 and new-generation 42 in that order. Each consumer must apply 41, 42, 43 exactly once in sequence. If recovery is impossible, record the last contiguous position and when new exposure was blocked.

Match windows and inputs. Sum CPU time, transmitted bytes, memory integrated over time (byte-seconds) and storage bytes read and written across all roles. Include serialization, copies, coordination, storage and delivery to each consumer. Isolate the **extra cost** of checkpoint restoration and overlapping execution during placement changes in the same units and count it once. Supply [placement selection](../architecture/placement.md) with production counts, per-consumer comparisons of results, availability and omissions, and costs.

Include operational logging and instrumentation overhead. Delay log consumption and check order stalls and missing required records separately. If a reduced-instrumentation control exists, report the difference and base qualification on the operational configuration.

Use one monotonic clock for each B1 stage and end-to-end timing. Include queue wait from the action’s start. Observe distributed endpoints in one clock domain. Never subtract monotonic timestamps across hosts. A socket trial omitting recovery costs for the requested failure scope cannot qualify that scope.

- For each consumer report sample count, p50, p95, p99, maximum, added latency over the reference, fraction finishing after the next quote and deadline miss rate. Time no-order decisions until decision completion. Separate unfinished cases from latency samples and count required cases unfinished by their deadline as failures.
- Record arrivals and completions per interval, queue depth, age of the oldest waiting input, backlog and memory usage. After a burst, time the return to the registered range under continuing normal traffic. If the backlog drains only after arrivals stop, recovery fails.

## When overall p99 is fast but every order is late

Use the `ceil(p × N)`th sorted sample for quantiles. Of 100,000 synthetic decisions, 99,500 no-order cases finish in 10μs and 500 required sends each finish in 80ms. Overall rank 99,000 is **10μs**. The send population has p99 **80ms**. All 500 finish after the next quote if it arrives 50ms later. In this arithmetic example 50ms is an arrival interval. Evaluate deadlines separately.

Report the metrics above and unfinished counts for all decisions, no order, new, cancel, amend, replace, hedge, reservation conflict and rejection. Include p99.9 only for sufficient samples and mark insufficient evidence below a preregistered minimum. Measure rejection through its confirmation. For multi-command actions record each command and completion of the last required step. Hedge purpose, conflicts and retries are labels on decisions and must not inflate totals.

| Control | Independent expectation | What the trace should reveal |
| --- | --- | --- |
| Baseline | All 500 require sending | 500 complete, all 500 after the next quote |
| Partial omission | The same 500 require sending | 495 complete, 3 unissued and 2 issued but unfinished. Denominator stays 500 |
| Separately inject 10 pre-send revocations | Block 10 of the original 500 candidates and send 490 | Check the 10 justified blocks separately. The remaining 490 are the send denominator. Sending any blocked command also fails. |

Compare by command IDs passing the independent final check. Never shrink the denominator based on observed rejections alone. Exclude unissued and unfinished items from completed latency distributions but count overdue required items as failures. Report required sends, decisions and commands separately and mark empty samples unmeasured. Overall p99 alone cannot qualify a low-latency path.

## Verdict and evidence for users

Inject timestamp precision loss, deliberately slow computation and recording delays separately. A test that cannot distinguish omissions, backlog and deadline misses cannot support a claim of compatibility.

Equivalence requires matching transitions without missing or multiply applied required events. Capacity requires no sustained backlog growth and compliance with queue and recovery limits. A low-latency plan must also meet every consumer’s latency constraints. Cost savings cannot offset failure on any other criterion.

The [strategy submission result](../contracts/core_loop.md) links the tested versions, load range, pass, fail or unmeasured status for each verdict, reasons and raw records. Keep estimated missed opportunities separate from actual fills and accounting profit and loss.
