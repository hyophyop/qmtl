---
spec_version: v2.0
---

# Running a strategy written once

Concept ID: `SDK-STRATEGY-IR`

The initial public SDKs are **Python and Rust**. The author chooses one. The SDK emits a language-neutral intermediate representation (IR) of operations, connections and required capabilities. The Haskell core checks semantics and binds operations to executable builds. The author does not rewrite the strategy in another language for execution.

**[Authoring and submission examples](../contracts/strategy_authoring.md)** compare basic calls and user extensions. A, B, B1 and M below are compatibility cases. The [template editing checks](../verification/event_rules.md) show which parts of the composable strategy IR are available in the packages.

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

## Composable strategy IR

Concept ID: `SDK-COMPOSITION`

**Design target beyond D2** · Use one verifier for templates and directly authored strategies in the [authoring examples](../contracts/strategy_authoring.md). The installed SDKs verify [expressions and private state](../verification/composition.md) and [registered operations and handlers](../verification/operations.md). [World policy](../contracts/core_loop.md) separately determines eligibility for review. Adding a strategy should normally require changes only in the author's module. The framework supplies types and operations. Executors supply market capabilities.

### What the author defines

| Component | Semantics to preserve |
| --- | --- |
| Inputs | Names, sources or [queries](computation.md), market roles, schema, units, observation purpose, ownership, timing, alignment and missing-data policies. Derive history requirements from windows and upstream dependencies. |
| Operations | Semantically versioned references, typed parameters, named input ports and output references. A single output can feed multiple consumers. |
| Private state | Logical key, owner scope, schema version, initial value, previous reads and next writes. Timers specify a key, clock, deadline expression and replacement, cancellation and firing rules. |
| Event handling | Event source and condition, required inputs, state and timer transitions, decision expression. For multiple results from one event produce a named collection in one transition. |
| Outputs | [Decision values](decision_algebra.md), markets and managed scope per named port. Data publication and storage are separate effect requests. Strategies cannot output dispatch commands or account write authority. |

Current-value edges within an event are acyclic. Previous state is an input and next state an output. Reading one's own next value in the same event is a `cycle`. Overlapping handlers writing the same state, timer or managed slot require an explicit selector or merge expression. Otherwise reject with `conflicting_write`. Declaration order cannot choose a winner.

The [independent example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_authoring.json) expands `confirmed` as follows. Each step of `ok` has been type checked. `previous` starts false.

```text
quote(X) ── ask,bid ── subtractTicks@1 ── ≥ 5 ticks ───┐
closedMinute(X) ── rangeTicks@1(30) ───── ≤ 12 ticks ──┼─ all → ok
inventory(self,X) ── add(1 lot) ────────── ≤ 2 lots ───┘
on quote(X):
  next(previous) = ok
  output = choose(previous AND ok, full(buy at bid, 1 lot), full(empty))
```

`all` and `AND` require all operands. `choose` evaluates the condition first and requires inputs only for the selected branch. Check types, authority and causality on both branches at submission. Use `choose` for short-circuit evaluation to avoid unnecessary costs or missing inputs. Preserve intermediate integer overflow and rejection locations when optimizing expressions.

### Haskell validation and transitions

These are proposed internal types. `p` identifies a checked program, `s` its state schema and `c` one [frozen observation](semantic_types.md). Hide constructors within the boundary and assign `nominal` roles to the markers.

```haskell
data Expr p c a where
  Read     :: Source p a -> Expr p c a
  Previous :: Slot p a -> Expr p c a
  Apply    :: Op p i a -> Args p c i -> Expr p c a
  Choose   :: Expr p c Bool -> Expr p c a -> Expr p c a -> Expr p c a

check   :: Registry -> Draft -> Either Refusal Checked
withProgram :: Checked -> (forall p s. Program p s -> r) -> r
bind    :: Capabilities -> Program p s -> Either Refusal (Plan p s)
restore :: Program p s -> Checkpoint -> Either Recovery (State p s)
step    :: Plan p s -> State p s -> Frame p c
        -> Either Fault (Progress p s c)
matchReply :: Pending p s c -> Arrival -> RawReply
           -> Either Rejection (Ready p s c)
continue :: Ready p s c -> Either Fault (Progress p s c)

data Progress p s c = Need (Pending p s c) | Done (Transition p s c)

data Outcome a = NoTrigger | Unavailable Reason | Unchanged | Emit a
```

The index `i` on `Op` and `Args` is the ordered list of port types. Registered operations share the `Apply` path. A `Source` refers only to permitted observations and a `Slot` only to private strategy state. Both `Choose` branches have the same result type. This sketch illustrates type relationships. Actual plans retain shared node references and versioned operations.

1. **Validation.** The wire boundary checks duplicate fields, sizes and versions. `check` obtains type evidence per port from the explicit registry and verifies connections, parameters, cycles, ownership, timing and effects. Only checked connections enter internal `Expr p c a` values. Price differences are in ticks, size sums in lots and comparisons require compatible units. Dynamic names still require validation.
2. **Preparation.** Derive capabilities from the graph. `bind` checks world policy per action, history supply, state recovery, builds and [placement evidence](placement.md). Precompute execution order and affected operations per event. Local computation can use direct calls without per-node queues or per-event SDK round trips.
3. **One event.** Owners supply applied inputs and reconciled inventory under the [time contract](time.md). `step` reads prior state and returns next private state, timer proposals and an `Outcome` per output. Defer writes that depend on unavailable expressions. Preserve independent ready updates. For example, a new quote can replace a timer while missing history holds a decision. On `Fault`, apply none of that transition and record the cause and location.
4. **Commit and recovery.** The state owner commits input positions, previous state version, transition and output references together. Never reapply duplicates. Recover timer registration and delivery by committed key. Separate owners handle [order planning and execution](execution.md). A failed strategy computation cannot roll back applied fills. Generalize the B1 scope and ordering checks above to state restoration. A schema change requires a verified migration and lineage. Otherwise hold with `unsupported_state_version` or `recovery_required`.

A purely local evaluation finishes with `Done`. For external computation, `Need` returns a call specification and continuation position. The runtime makes the call and supplies the reply and arrival evidence. Pure `matchReply` checks program, build, call key, frozen inputs, lineage, state version, deadline, result types and managed scope. For example, quarantine a write to a sell slot from a buy-only handler. A `Ready` packages the original pending call with its validated result so callers cannot attach it to another pending call. The owner accepts only the first match and resumes computation with `continue`. Commit no outputs of an incomplete transition. Late or duplicate replies cannot advance another event or repeat a result.

`NoTrigger` means the event has no applicable decision expression. `Unavailable` means a required observation is missing. `Unchanged` is a valid decision requesting no change. An empty full set is an `Emit`. The executor continues independent risk reduction and expiry handling.

### Recording declaration version 3

The [independent declaration and refusal sites](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/composition.json) specify the initial `ir=3` scope. Negotiate `strategy@3` before sending this format. In the version 2 UTF-8 JSON envelope, `decision.op` becomes `compose@1`. The first entry in `markets` owns the full bid slot `buy` and inventory. Ports are `[name, source, unit]`. Market-qualified `X.ask`, `X.bid`, `X.inventory` and `X.minute` read ask, bid, own inventory and closed minute bars for that role. Prices use ticks and quantities use lots. Declare only referenced ports.

- Expressions use `[tag, arguments…]`. `read` names a port and `previous` a private slot. `ticks`, `lots` and `bool` are typed constants. `subtractTicks@1`, `add@1`, `le@1`, `ge@1` and `and@1` take left then right. `rangeTicks@1` takes closed minutes and a count of 1–512 consecutive bars. Report the latest missing end. `choose` takes condition, yes and no. Both branches undergo validation at submission. `bid` takes managed slot, price in ticks and positive quantity in lots. `empty` is an empty full set with the same scope.
- Each `updates` entry is `[name, initial value, next expression]`. Reads see the state before the event. Determine availability for each write. Increment the state version once per event with at least one write, even if the value repeats. Recover `output`, state version, values and input positions together. The second 41 has the same occurrence time and is received and applied 1ms later.
- Evaluate on `quote` and optionally on the first application of a `fill`. Specify `timer`, a positive `ttl_ms` and `expiry=["invalidate","withdraw"]` together to measure lifetime from quote receipt, invalidate the quote on expiry and propose withdrawal. Recorded order breaks ties. Fill and timer choices are independent.
- In a recording, `{"type":"advance","at":[100,100,100]}` advances the clock to 100ms without another market observation. All three times must agree. Process earlier expiries first. If a timer is still due at precisely that instant, apply it at this row. Otherwise report `no_trigger`. Delivering an old timer key uses `timer`.
- The initial subset permits depth 32 from a root at depth 0, up to 8,192 nodes per output or update expression, and up to 32 update keys. Count each use after expanding shared references for transport. Market and state names contain 1–80 ASCII letters, digits, `_` or `-` and start with a letter or digit. Recovery checks the last committed row's state against the run, program, input and build. Hold with `recovery_required` on a mismatched schema, version or value.
- Sort triggers, ports and state keys while preserving operands and market roles. The exact stateless 60-bar B and the matching B1 with both fill and expiry in the [authoring examples](../contracts/strategy_authoring.md) map to their canonical version 2 declarations. Do not reassociate tick expressions, simplify arbitrary guards or drop state to claim equivalence. Keep the original of any unsupported declaration intact.

### Closed-bar and two-market expressions

[Declaration, editing and round-trip cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/event_rules.json) cover a recording extension sent after both SDKs check `strategy@3` and `strategy-events@1`. Existing v2 templates require no additional features. The v3 expression, unit, size, scope and selected-branch rules remain in force.

- `on_close@1` triggers on `bar`. In one market, each newly applied final bar or correction reads that event's `X.close ← bar.close` in ticks. The `output` is a nonnegative target in lots, including zero. The executor accounts for existing holdings and open orders. [Target positions](decision_algebra.md) support evaluation and simulation. Quote-only review policies refuse them at `review.policy`.
- `on_either@1` triggers on each `quote` from either market. Read the latest applied price on each side. The application time must be strictly earlier than each receipt time plus a positive `ttl_ms`. A missing or expired input holds at `alignment`. This requires no equal occurrence times, expiry timer or order change on the other market. Preserve recorded order even at equal timestamps.
- Read named ask and bid ticks with at least one price from each market. With `slot="buy"` the `output` selects between partial changes of the form `["partial_bid","buy",price expression,positive quantity expression]` and `["unchanged"]`. Keeping a quote preserves its current order. The primary account and the peer's opening orders and fills follow M's application order.
- These declarations have no private writes or timers. Expressions use event inputs, typed constants, integer arithmetic, comparisons and selection. Registered unary calls require `operations@1` and a matching build. Bind the calls to `X.target` and `X.buy` respectively. Negative targets and nonpositive partial quantities are `invalid_size`. Intermediate overflow is `overflow`. Reject invalid constants at submission and invalid computed values before use.
- Normalize only exact A and M expansions to `target@1` and `cross@1` in v2. Preserve the comparison threshold, positive quantity and lifetime as parameters. A nonzero false target or a different bid price expression retains v3. Never reorder operands or market roles. Acceptance and retry use the verified graph and original binding.

A v2 `filter` preserves the registration name, `revision=1` and the integer tree from root depth zero through depth eight. Apply the `signal` first. On a later quote or triggering fill, use it strictly before its original `expires`. Receipt alone does not trigger a judgment. Missing and expired observations hold at `signal`. Preserve operands, source bindings, revision and intermediate overflow. Refuse unsupported versions, fields or expressions without changing the source or accepting a request.

### Per-expression inputs and named outputs

[Primary bars and peer prices](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/aligned_outputs.json) uses `on(x).aligned_inputs(y)` and `observe(name, expression)` in both SDKs. Either or both options on `compose@1` under `strategy@3` require `strategy-outputs@1`. Report a missing feature at `/decision/alignment` before `/decision/outputs`.

- With `alignment="same_time_inputs"`, only a new quote on primary X triggers a judgment. The last applied peer quote on Y is readable only if its occurrence time equals X's. A late Y cannot revise a past decision. Only expressions demanding that price wait for `alignment`. Existing `same_time` still applies to the whole event.
- This mode allows X's finalized minute windows and inventory. Initial history and later `bar` events belong to X alone. Reject a Y bar port or event. Windows and revisions follow the [time contract](time.md). Reject an unused Y and equal roles. Rebind both roles and their inputs together.
- `decision.outputs` contains 1–32 entries of `[name, unit, expression]`. Units are `bool`, `ticks`, and `lots`. Use the state key syntax. Reserve `buy` and reject duplicate output names. Private state and outputs have separate namespaces. These values confer no authority over state or accounts.
- Evaluate private writes, named values, then `buy`, in key order within each group. All read the same previous state. A choice reads only its selected arm. Missing writes keep the old values. Commit ready writes in one revision per event. A computation fault rejects the entire transition. Preserve shared calls and window evidence within the event.
- On judgment rows, `outputs` records each name as `["emit", value]` or `["unavailable", reason, missing time or null]`. Use the private state encoding for values. Non-triggering rows and duplicates carry no earlier result. Missing buy inputs and side outputs leave outstanding reservations intact. Check all committed outputs and obligations on resume.

### Applied fills and state reset at expiry

The [quote, fill and expiry case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/reactions.json) adds two choices to `compose@1`. Either requires both `strategy@3` and `strategy-reactions@1` before submission. The [installed SDK checks](../verification/reactions.md) cover each choice. Omitting them preserves the previous graph, state and wire format.

- Boolean `["is_fill"]` is true only for a decision on a newly applied fill of this strategy’s order. It is false on a quote. A fill decision reads inventory after one posting and the previous private state. Unmatched conditional liquidity and duplicate notices cause no decision. A rule without a `fill` trigger rejects this expression even in an unselected branch with `unsupported_trigger` at `fill`. A quote or fill choice reads only the inputs required by its selected branch.
- `decision.reset_on_expiry` is a nonempty list of private state names to reset. It requires an explicit expiry timer with `["invalidate","withdraw"]`. Declare each name once and store them sorted. A repeated name yields `conflicting_write`, an unowned name yields `foreign_state` and missing expiry yields `unsupported_trigger`. The reset is separate from quote and fill updates.
- Valid expiry invalidates the quote and requests withdrawal. Restore all listed states to their own initial values together and advance the state version once, including writes of the same values. Preserve the other states. Without the list the state version is unchanged. Expiry invokes no ordinary decision, update or registered calculation. A withdrawal request alone releases no outstanding reservation.
- If time advances past the expiry derived from the original receipt, apply expiry first. At equal times follow recording order. Superseded timers and redelivery of the same key create no transition or command. Recovery checks the current quote, original deadline, state version, orders and fills at the same committed cut.

### Connecting operations by name

`op(ref, inputs, params)` expands [named inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/named_inputs.json) to existing expressions while authoring. It adds no wire format or execution permission. Binary inputs below are `lhs` and `rhs`. Binding order is irrelevant. One value may feed multiple ports. Preserve operand roles and grouping.

| Python reference | Rust reference | Inputs → result | Parameters |
| --- | --- | --- | --- |
| `"subtractTicks@1"` | `SubtractTicksV1` | Two ticks → ticks | None |
| `"rangeTicks@1"` | `RangeTicksV1` | `minutes(market)` at `bars` → ticks | Consecutive finalized bars at `count` |
| `"rangeTicks@2"` | `RangeTicksV2` | `minutes(market)` at `bars` → ticks | `count` and `max_age_ms` |
| `"add@1"` | `AddV1` | Two ticks or two lots → same unit | None |
| `"ge@1"`, `"le@1"` | `GeV1`, `LeV1` | Two ticks or two lots → Boolean | None |
| `"and@1"` | `AndV1` | Two Booleans → Boolean | None |
| Registered unary calculation | Borrowed unary calculation | Ticks at `delta` → ticks | None |

Python built-ins take a dictionary or a list or tuple of name and value pairs. If the source can contain duplicate names, pass the pairs before converting to a dictionary. Rust built-ins constrain version, arity and units statically and check names and window sizes at runtime. In both SDKs inputs and parameters are separate. Report the name with `invalid_port` for unknown names, `duplicate_port` for duplicates or `missing_port` for omissions. The window is an integer from 1 to 512, excluding Booleans. Reject invalid sizes with `invalid_size` at `count`. Unit errors and unsupported operations in files retain their existing error sites. Registered calculations keep the binding and build checks below.

### Verified operation calls

The initial execution scope of the [function examples](../contracts/strategy_authoring.md) and [independent checks](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operations.json) is a recording world offering `strategy@3` and `operations@1`. Convert supported Python and Rust syntax into a calculation with closed dependencies. Never transmit client source, binaries or arbitrary invocation addresses. Reject unsupported expressions, calls and external effects during conversion.

As the [binding cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operation_bindings.json) show, the same name can refer to a different computation. Check the constructors and observation branches actually used by the function body when creating a declaration. Reject before registration or submission so the name and semantic version remain available. Never call the user's function to infer equivalence.

- Python checks supported signatures and bodies as syntax. Where used, `Ticks`, `Full` and `Missing` must refer to their SDK definitions, and `isinstance` to the built-in function. An enclosing function's binding takes precedence over a module binding. References to the same objects are accepted. Empty references, substituted constructors and wrappers pointing to the original function's source give `unsupported_operation` at `source` in the `operation` stage. Conversion never evaluates strings in type annotations.
- Rust checks the declared inputs and result against SDK types. `Ticks` and `Ok` must refer to the SDK tuple struct constructor and the standard library enum variant constructor, respectively. A different function with the same signature fails at compile time. Aliases for the same types and re-imports of the same constructors are accepted.
- Declarations that pass these checks retain their existing registration semantics, independent checks and builds. Later rebinding a local name does not change the declaration.

- A registration specifies `[name, semantic version, calculation, parameter]`. The name joins two identifiers with a dot. The version and parameter are positive signed 64-bit integers. `floor_div` divides one tick value by a positive integer and rounds down toward negative infinity. `confirm_bid` reads a prior condition, current eligibility and tick price. The next state equals current eligibility. When both conditions hold, propose the current price and the specified positive lot count for `buy`. Otherwise propose an empty full set in the same scope.
- The example world supplies `desk.half_edge@1` and `desk.confirm_bid@1`. Verify other names and versions with `world.register` and pin them in the subject's registry. Check evaluation permission for registration. Identical registration is idempotent. Another calculation for the same name and version gives `conflicting_registration`. Before execution bind the registered semantics to available verified evaluator and verifier builds and placement. Without an approved build report `no_artifact` at the consumer. The graph records semantics. The request and execution evidence record the resolved build.
- A unary expression uses `["op",specification,tick expression]`. For two markets `markets` lists the primary market first. `alignment="same_time"` assumes compatible ticks and requires the primary quote's occurrence time to equal that of the already applied peer quote. Peer arrival alone triggers no decision. `decision.op="handle@1"` has `slot="buy"`, a `handler` specification, `state=[name,initial]` and `inputs=[eligibility expression,price expression]`. One call produces next state and intent together. Duplicates or missing required inputs skip the handler.
- For a composed strategy, list each registered operation and its build once in the plan. Use the expression order for [required features](#strategy-features), including unselected branches of named outputs. Both SDKs check first-use order, omissions and duplicates. Evaluation calls an operation only when the expression demands it and its inputs are ready.
- With `same_time` the time constraint applies to the whole event before branch selection or private writes. Preflight lists kernel exchanges and new processes per placement for computing a fresh recording to completion. Elapsed time is unmeasured. Planning on start or resume, storage and permission checks are separate.
- Freeze inputs and compare run, graph, build, operation, call key, event and position, input and lineage, previous state version, arguments, authorized slot, opening time and deadline. Both endpoints are inclusive under the [time contract](time.md). Recordings use a predetermined 5ms virtual budget from event application. Independently check the result. Only the first matching result with receive evidence applies to its own event. Late or duplicate replies cannot change another event's state or orders.
- Computed transitions are provisional. The owner persists pending calls and results and links decisions, state and commands only to matched results. Recovery may repeat pure calculation. Never commit a result or command twice for the same call. Preserve applied fills. Hold with `recovery_required` when recovery evidence is damaged.

### Confirmation with a reason for missing input

The [optional input example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/optional_input.json) selects `confirm_observed` on `handle@1`. An `Observed[bool]` or `Observed<bool>` parameter makes only eligibility optional. The two expressions in `inputs` retain the existing confirmation handler's units. This form runs on quotes for one market.

- `arguments` contains prior state, observed eligibility and price in order. The middle value is `["ready", boolean]` or `["missing","closed.minute",missing end]`. The end is a signed 64-bit millisecond timestamp. [Closed bar selection](time.md) determines the missing position for a gap or an absent usable bar. When using an age limit, `bar_windows` also gives the reason.
- A present value produces the state and full intent of `confirm_bid`. An observed absence sets the next state to false and returns the empty set for `buy`. The state version advances once on application. Price remains required. Never turn missing prices, alignment failures, duplicates or computation faults into optional values. Preserve the arguments and build of `confirm_bid`.
- Registration checks prior states false then true at price four ticks. For each, check `ready` false, `ready` true and `missing` at −60,000ms in order. Bind the reason and position to the call and reply. The first consumer of `operation-observed@1` is `/decision/inputs/0` in a declaration and `/package/semantic/2` during registration. Reject a missing capability at stage `operation`. If `operations@1` is also absent, report it first.

### Sharing registered calculations within an event

- For `compose@1` the author selects `decision.share_calls="identical@1"` with `share_calls()`. Omission keeps a separate request at each occurrence. `separate_calls()` removes the selection. Sharing changes the graph and request. Both SDKs check `strategy@3`, `operations@1` and `strategy-call-sharing@1`. Reject an unknown value with `unsupported_operation` at `share_calls` and a selection without a registered calculation with `missing_port` at `edge`. Other decision forms including handlers do not accept this selection.
- On [one frozen observation](time.md), group unary calls only for the same registered specification and the same entire ordered argument tree. They must have the same lineage, prior state version, allowed build and scope in one run and event. Distinct expressions that produce the same value stay separate, as do other events with the same input. The cache ends with the computation of this event.
- Evaluate private updates in name order before the decision expression. Evaluate operands from the left and request inner results before outer ones. Only the guard and selected arm of `choose` run. A missing or unselected argument produces no outer call. Further consumers get the result and original observation evidence. Only the first demand leaves a call key, wait and reply. State and command commits, recovery and deadlines follow the [registered calculation checks](../verification/operations.md).
- The [independent case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/call_sharing.json) distinguishes two consumers from controls using different expressions.

### Finalized minute bars with an age limit

Apply the fallback policy for [finalized bars](time.md) to the range over minute bars. `["rangeTicks@2",["read","X.minute"],count,max_age_ms]` uses the `continuous-minute@1` calendar with closes every 60,000ms. Observe at the event's application time. Check `strategy@3` and `strategy-bar-age@1` before sending. This semantic version fixes both interval and calendar. The existing `rangeTicks@1` still requires the latest scheduled close.

- `count` specifies 1–512 consecutive bars. `max_age_ms` bounds the age since the newest usable finalized close. It admits 0 through the maximum signed 64-bit integer. Equality with the limit is valid. A missing limit produces `missing_port` and an invalid one produces `invalid_size` at `max_age_ms`. Never downgrade an unsupported expression.
- Select the latest finalized bar, then require `count` consecutive bars ending there. Never skip holes or retry with an older window. The age limit applies to the ending bar. Check receipt, application and finality for all the other bars at the same cut. History requirements count the bars in the window. Raising the age limit does not turn missing periods into bars.
- For the [recording](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/bar_age.json), include each demanded v2 window once in the row's `bar_windows` sorted by `count` and `max_age_ms`. Each entry carries both parameters and `required_ms`, `status`, `end_ms`, `revision`, `age_ms`, `width` and `missing_ms`. Use `null` for inapplicable values among the last five. `ready` reports the chosen bar and width, `expired` the excluded bar, `no_close` the absence of a finalized bar, and `gap` the first missing close within the chosen window. The missing time is the gap's close when present and the required close otherwise. Omit entries for unselected expressions and events without evaluation.
- Review preparation selects windows under each policy at the preparation cut and reports missing closes in the union of their requirements. If there is no eligible anchor, count backwards from the required close. Recompute the anchor after supplementing history visible at the cut.
- Recheck age within the same minute. Late arrivals or revisions cannot change earlier decisions. Keep different limits and the required-close policy separate. `window` changes only the count. Interpret `op` and shorthand declarations identically.

<a id="strategy-features"></a>

### Required strategy features and first use

The [independent feature examples](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/feature_sites.json) refer to the canonical declaration. Offline `explain` adds one `[feature, first use]` pair per requirement to `required_features`. Each path starts at the root and separates fields and zero-based array indices with `/`. A first use identifies an expression to edit. It conveys no observation time, execution order or call count.

- A version 2 template shows `strategy@2` at `/ir`. Version 3 lists only the features it needs in this order — `strategy@3`, `strategy-events@1`, `strategy-reactions@1`, `operations@1`, `strategy-call-sharing@1`, `strategy-bar-age@1`, `operation-observed@1`, `strategy-amount-state@1`, `strategy-outputs@1`. There is no automatic upgrade.
- After `/ir`, check the form at `/decision/op`, resets at `/decision/reset_on_expiry`, the handler at `/decision/handler` and sharing at `/decision/share_calls`. Then visit `updates` by name, `outputs` by name and finally `output`, or the handler's `inputs` in order. Visit the root and every branch from left to right. For `is_fill`, `op` and `rangeTicks@2`, point to the whole expression. Exclude state names and registration metadata from expression traversal.
- For valid declarations check world prerequisites and `campaign@1` for a review first. Then reject the first missing feature in the list with `unsupported_capability`. Preserve the feature name in `context.port` and add the path in `context.consumer`. Registered calculations use stage `operation` and others use `strategy`. After connection negotiation, send no unsupported declaration and save no request reference. Preserve prior requests and receipts during recovery.

### Editing private state and buy output

The [state editing example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/state_edit.json) applies to an expanded `compose@1` declaration. The same rules apply to expressions built locally and those read from the other SDK.

- `update_for(name)` returns the private state with its name and initial value, plus the expression for the next value. `add_update` requires a new name. `replace_update` requires an existing name and can change both the initial value and the expression. Missing state reports `foreign_state` and duplicate writes report `conflicting_write`, both with the name. An expression moved to another strategy may read only states declared by the recipient.
- `output_for("buy")` and `with_output` read and replace the full buy expression. A different slot reports `unauthorized_effect`. Targets, partial changes and registered handlers report `invalid_port` with `updates` or `buy`. Keeping a partial order and withdrawing a full set have distinct meanings.
- Each edit validates a new declaration and infers market inputs and history again. Other assignments, alignment, triggers, expiry actions and call sharing survive. A conflict with the new expression rejects the edit. Restoring an identical expression gives the original canonical request. Success and failure both preserve the source and previous runs. The wire format and [evaluation of previous values](../contracts/strategy_authoring.md) stay the same.

### Remembering ticks and lots

The [independent case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/amount_state.json) allows prices and quantities in private `compose@1` state. Each name has a fixed unit.

- Initial and recorded values are booleans, `["ticks", n]` or `["lots", n]`. Numbers are signed 64-bit integers. Reject unitless integers, other expressions and malformed values with `type_mismatch`, and out-of-range integers with `overflow`, naming the slot. Validate stored numbers separately from the price and quantity allowed on an actual bid.
- Booleans keep `["previous", name]`. Read prices with `["previous", name, "ticks"]` and quantities with `["previous", name, "lots"]`. An inconsistent unit in a declaration, read, write or replacement reports `type_mismatch` and the name. Check even branches that may never run. Registered confirmation handlers retain boolean state.
- Require `strategy-amount-state@1` at the initial value of the first numeric slot in name order. The initial value defines the unit even when an earlier expression reads the slot. Boolean-only declarations need no such feature.
- Other writes and output cannot see new values from the same event. An unavailable write retains its previous value and unit. Expiry restores only the selected initial values. Arithmetic failure commits no partial updates or orders from that event. Check names and units along with the version and record at recovery. The first state difference preserves each slot's unit.

### Extensions and compatibility

- **Composition.** Expand user functions that build declarations at authoring time. Register new primitives with input and output types, units, numerical rules, state and time dependencies, failure contract, semantic version and independent cases. Subgraphs must preserve state and delayed-label dependencies. Bind actual Python or Rust functions to reproducible code, dependencies, input and output formats, state recovery and evidence of effects. Record external observations through separate providers. Never run unverifiable code as a pure operation.
- **Eligibility.** Match required capabilities to the action independently of strategy names. For example, reviewing M requires two-market alignment, partial quotes, order attribution, shared limits and a policy that assesses those results. Use the same definition where these are available. Return `unsupported_capability` and the location of a missing requirement. Separate evaluation needs from actual dispatch requirements. Preserve existing quote review under `institutional@1`.
- **Normalization.** Expand templates, declaration functions and equivalent defaults. Remove display names, local variable names, source language and incidental enumeration order. Connect ports by name. Preserve market roles, output slots, initial values, event ordering rules and semantic versions. Separately from [graph identity](computation.md), freeze input revision, world, action, account, slot, deadlines, receiver and placement requests in the canonical request. Retry with the original resolution. Changed inputs or execution requirements require a new request even for the same strategy.
- **Transition.** Preserve existing `ir=1` and `ir=2` semantics, receipts, retries and checkpoints. Expand `Target`, `Quotes` and `Cross` through compatibility paths for A, B/B1 and M respectively. Expand the implicit count for `rangeTicks@1` in legacy B and B1 to 60 closed bars. Negotiate the new declaration format explicitly. Never send `ir=3` to legacy readers or drop states or triggers they cannot express. Allow only equivalent conversions after comparing the original format and [existing cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy.json). Byte encoding of the new format, build choices and performance await implementation trials.
