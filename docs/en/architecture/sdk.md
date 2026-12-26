---
spec_version: v2.0
---

# Running a strategy written once

Concept ID: `SDK-STRATEGY-IR`

The initial public SDKs are **Python and Rust**. The author chooses one. The SDK emits a language-neutral intermediate representation (IR) of operations, connections and required capabilities. The Haskell core checks semantics and binds operations to executable builds. The author does not rewrite the strategy in another language for execution.

The [M10 market data contract](../contracts/market_data.md) shows how Python and Rust specify connection counts and pass settings to the execution plan.

## Common submission boundary for data DAGs and strategies

**D2 · Initial operations** — Start with versioned built-ins for the [two submissions](../contracts/first_run.md). Both SDKs express sample quote collection and publication, QuestDB storage, a single fixed [TagQuery](computation.md) subscription, integer tick subtraction and the trailing three-event mean in the same IR. Declare tag matching, cardinality, fixed membership, ports, units and window rules. Once three events are available, emit the exact ratio of their sum divided by 3. Display rounding must not affect decisions.

The first wire format uses `ir = 1` in the [data DAG examples](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/data_dag.json). Versioned operations connect source and output. Declare each subtraction port once as a name and source field pair. Reordering pairs or tags preserves meaning. Duplicate port names and delayed label inputs are rejected. Mode, authentication and addresses belong to the session outside the DAG.

Exclude arbitrary callbacks from the initial set. In follow-up trials, author one strategy with state, triggers and one registered user operation once per SDK. Compare replay, restart and execution using the same submission. Built-in coverage cannot establish user-function support.

The runtime performs declared storage and publication effects after authorization. If user functions need time, randomness or external state, supply explicit inputs and record values and application positions. Without evidence excluding hidden effects, do not register or reuse a function as pure.

## Strategy B reads quotes and fills

This **pseudocode** illustrates what both SDKs should express. This follow-up strategy trial covers named inputs, integer arithmetic and comparison, window aggregation, conditional selection, owner-provided inventory views and quote intents by slot. The executor supplies data and reconciles fills.

```text
on each Quote q after applying earlier FillNotice events
  owned  = inventory(strategy=B, market=q.market, at=q.cut)
  spread = subtractTicks@1(lhs=q.ask, rhs=q.bid)
  width  = rangeTicks@1(last=60 finalized minute bars, at=q.cut)
  bidOK  = spread >= 5 ticks and width <= 12 ticks and owned < 2 lots
  size   = if bidOK then 1 lot else 0 lots
  emit fullQuotes(slot="buy", bid=q.bid, remaining=size) when size > 0
  emit fullQuotes(empty) otherwise
```

`rangeTicks@1` subtracts the minimum low from the maximum high across 60 consecutive finalized bars selected by the [time contract](time.md). In sharing comparisons, A extends the minimal closed-bar example below with the same quote and history features as B. Plan `width` and `spread` independently. Combining them with B’s inventory makes `bidOK` private to B. Unless specified, the cases below assume complete history with width 12 ticks.

Inventory reflects fills after order attribution and deduplication. In this example a fill alone does not trigger a new quote decision. Missing required quotes, history or inventory return `unavailable` with a reason. An empty full set is an explicit [quote intent](decision_algebra.md) to withdraw managed slots.

| Applied events | Independent expectation |
| --- | --- |
| Attributed inventory 1, Q41 with ask 9 and bid 4 | Spread 5 ticks, desired bid 4 ticks with 1 lot remaining. Keep an identical existing order. |
| B receives two notifications of buy fill F8 for 1 lot, then Q42 at the same prices | Inventory 2, empty set. Count F8 once. |
| Separate run applying F8 after the Q42 decision | Q42 sees inventory 1. Later quotes see the updated inventory. |
| Inventory 1, ask 8 and bid 4 | Spread 4 ticks, empty set. Preserve a one-tick difference at the threshold. |
| Q41 prices and inventory, width 13 ticks | Empty set. This is a withdrawal decision from valid observations. |
| One required finalized bar missing | Return `unavailable` with the gap position. No withdrawal intent. |

`q.cut` pins source inputs and state. In the [Q41 control](time.md), the quote frozen at 1μs yields a spread at 3μs and a decision at 8μs. Q42 arriving at 2μs is a separate trigger. An independent external feature first received at 3μs cannot supply a missing Q41 input. The SDK exposes the cut, computation completion, decision deadline and final dispatch check separately.

## Three strategies with different state and triggers

The graph inside a decision is acyclic. Declare transitions across decisions as `(prior private state, applied event, frozen observations) → (new private state, decision or hold reason, proposed timer changes)`. The caller persists state, registers timers and dispatches commands.

| Minimal case | Trigger and state | Independent expectation |
| --- | --- | --- |
| A · closed-bar target | On first application of a finalized minute bar version, target 8 if close is at least 9 ticks, otherwise 0. Start with no position in the input stream. | No decision on an unconfirmed bar. Close 9 yields target 8 once. Ignore identical notices and record corrections as separate versions. |
| B1 · stateful quoting | Extend B with immediate fill decisions and timer expiry. Private state holds the last valid quote and timer ID and expiry position, all initially absent. | On each valid quote reset the timer to its receipt time plus the validity interval declared by the strategy. Reevaluate on new fills using updated inventory and a valid quote. The current timer's expiry invalidates the quote and proposes withdrawal of managed slots. |
| M · multiple markets | Trigger on every X or Y quote and read spreads in matching units and per-market positions. When both are fresh, propose buying 1 on X alone if X is at least 2 ticks wider than Y. For a smaller gap keep current orders unchanged. | X at 5 ticks and Y at 3 yield a proposal for X alone. Stale Y yields unavailability. Each owner continues handling orders and fills in its market under the same account limit. |

[Initial orders and fills in M](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy.json) are simulation only. The optional `schema=1` input `standing` records a previously confirmed unfilled buy in the second market at the opening cut. It must be the first event. Its order ID must start with `P`. Charge the full remaining order to the shared account before new decisions. Never count it as a new send or initial approval. `markets_state` lists the market, inventory and working order in declaration order. Initial inventory belongs to the first market. The second starts at zero. Check the market and order on each fill and deduplicate fill IDs within orders. A missing order or market mismatch must hold execution. Skip a conditional simulated fill only if the corresponding order is absent.

### Replaying and restarting B1

- **Trigger comparison.** When F8 raises inventory from 1 to 2, B waits for the next quote and B1 emits an empty set immediately. Duplicate F8 causes no inventory update or further decision for either. The ledger books the fill once.
- **Same-time ordering.** Process simultaneous F8 and timer T in recorded application order. Here applying the timer changes private state. Executor freshness checks and authority expiry are independent. F8 first yields an empty set at inventory 2 followed by withdrawal on expiry. T first yields withdrawal, then F8 updates inventory and returns quote unavailable. Avoid duplicate cancellation of a slot already pending cancellation. Ignore late notifications for superseded timers.
- **Sequence and receipt delay.** Compare known positions in the same market and session with their original content to distinguish duplicates and conflicts. Skip an unseen position below the first observed one as `outdated` without reversing positions, quotes or reservations. A new quote already expired on application must preserve any outstanding withdrawal. At equal time respect application order of the current timer. Record cancellation once and preserve open quantity until confirmation or fill.
- **Recovery control.** Receive the last quote at 0ms with a validity interval of 100ms and stop at 60ms. Recovery at 80ms preserves T's expiry at 100ms. Recovery at 120ms replays expiry at 100ms before subsequent events. An already applied T causes no further decision. These times are synthetic test inputs.
- **Recovery.** Key private state by world, domain, strategy version, instance and market scope. Persist owner generation, schema and state revisions, committed input positions, processed triggers, last quote, timer ID, clock reference, original expiry and firing status together. Fence the prior owner on restart or relocation and replay after the reconciled position. Process overdue expiry once in recorded order. Hold with `recovery_required` if clock or event order cannot be restored. Never extend expiry by a fresh interval.

### Application order for M

M’s instance commits its trigger order, pinned X and Y positions and private state together. Both spreads are fresh and start at X 4 and Y 3. Updates X 5 and Y 4 arrive at the same time. Applying X first gives a difference of 2 and one proposal followed by no change. Applying Y first gives no proposal. A restart between updates must recover the original order and proposal count. Final market values alone cannot reproduce this path. Unrelated strategies need no global ordering.

### Verification scope by SDK

| Authoring path | Target submission and replay checks | Example unsupported results |
| --- | --- | --- |
| Python SDK | The [installation trials](../verification/progress.md) cover independent A, B, B1, M and registered operations, timers, delayed input, recording and restart. Qualify deadlines separately. | Missing trigger `unsupported_trigger`, Python function without executable build `no_artifact` |
| Rust SDK | The [installation trials](../verification/progress.md) cover independent A, B, B1, M and registered operations, timers, delayed input, recording and restart. Qualify deadlines separately. | Incompatible recovery schema `unsupported_state_version`, no multi-market alignment `unsupported_alignment` |

Rejection rules apply to both. Write each form once per SDK and reuse that submission for replay, restart and relocation. Track code, build and pass, fail or unverified status per capability. If tests cover only built-ins, disclose that scope. In the D2 follow-up compare required builds, call boundaries, rewrite counts and deadline compliance across SDKs. Exclude manual rewrites in another language from support evidence.

### Strategy wire example and registered operation

The [independent declarations and inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy.json) use strategy wire format `ir = 2`. In this example `version` is a wire alias of `ir`. Do not supply both. The first data DAG stays at `ir = 1`. Market order determines the two roles in M. Normalize ports and triggers by name. Each input lists a name, source field and type. `target@1` returns a position target, `quotes@1` returns the complete set for one slot and `cross@1` proposes a partial change for the first market. Each market executor retains ownership of its orders.

The registered example adds a `signal ← observed.signal` tick input and `decision.filter` to B1. The author supplies a registered name, revision and pure integer tick expression. Its result is tested against the minimum spread. The grammar consists of `spread`, `signal` and `constant` atoms and binary `add`, `subtract`, `min` and `max`. The full expression contributes to the operation's meaning. Record an external signal separately with its observed time and application order. An absent input is unavailable. Unregistered callbacks cannot execute.

Distinguish fill simulation from replay of observed events. The fixture's `on_order` supplies notices only when the simulation generated that order. Replay restores original notices for confirmed orders. Request reconciliation for an actual notice without a matching order. Observe intent, risk checks and reservation, recorded dispatch, response and fill separately.

## Submission and validation boundaries

1. **Wire format** checks format version, required fields, lengths and data types. Resolve aliases and reject a repeated canonical field as `duplicate_field` even for equal values. Return `unsupported_schema` for unknown mandatory fields or versions.
2. **Logical graph** checks operation IDs and semantic versions, named input and output ports, schemas, units, parameters, time, triggers, precision, ownership scope and required capabilities. Reject cycles and missing or duplicate ports. Check [value semantics](semantic_types.md) and [decision time](time.md) throughout the graph.
3. **Execution binding** pins the validated [graph ID and build digest](computation.md) per operation. The artifact catalog includes provided capabilities, supported environments, input and output contracts, dependencies and numeric rules. Return `no_artifact` for a missing build and `artifact_mismatch` for a runtime digest mismatch. Block substitution and request revalidation.
4. **Placement and approval** use the [placement planner](placement.md) to select invocation and delivery boundaries per segment. Return graph, build and placement IDs, qualified load, deadline verdict and elimination reasons. Approval and [final send checks](execution.md) are separate.

`subtractTicks@1` takes two integer tick values and returns signed integer ticks. Reject overflow. Approximate operations must declare units, rounding and tolerances. Different intents, quantities or rejections fail equivalence even within numeric tolerance.

| Variation | Expected verdict |
| --- | --- |
| List `lhs ← ask` and `rhs ← bid` connections in reverse order | Same graph and result 5 |
| Swap values bound to the ports | New graph and result −5. Comparison is false |
| Unknown port, incompatible units, unsupported operation or semantic version | `invalid_port`, `type_mismatch`, `unsupported_operation` respectively |
| Feed a future label into live computation, read foreign mutable state, emit a send command from a strategy | `noncausal_input`, `foreign_state`, `unauthorized_effect` respectively |
| Recoverable ports and time semantics in an earlier graph | Convert explicitly and revalidate. Read the cache only with matching lineage and execution key. |
| Unrecoverable semantics or changed build | Reject the former. For the latter, validate the new build, isolate caches and check [recomputation conditions](computation.md). |

Rejections identify the stage and first offending port. Check whether both SDKs produce the same graph and whether each consumer meets independent expectations. A shared wrong answer fails.

## Preparation and per-event costs

Parse, discover and backfill inputs, select or transform builds and warm up at submission. Bind triggers to the state slots they update in each [execution region](placement.md). For each candidate of the same graph, report copies, serialization, network transfers, waits and cross-language calls at each boundary. No per-quote call to an SDK process or policy server is required.

Check purity, state ownership and recovery for registered user operations. In [execution trials](../verification/replay.md), separate setup, invocation and allocation for locally transformed builds, conversion and copying for in-process language boundaries, and queueing, serialization, transfer and return for separate workers. Do not assume automatic translation of arbitrary functions. Return unsupported if no artifact preserves their semantics. If a worker or other path is executable but lacks evidence for the required latency, return `unqualified` and available alternatives. Never silently relax user requirements.

[Execution trials](../verification/replay.md) bind source from one SDK, generated IR, transformations, placement records and recording-adapter output together. The other SDK reads the same input and rejection cases independently. Test paths originating in each language and show only verified capabilities and load ranges in [submission results](../contracts/core_loop.md).

Submit separate runs for [training, decisions and grading](../contracts/forecast.md) in the research world. Both SDKs pass run IDs together with model and forecast fingerprints.
