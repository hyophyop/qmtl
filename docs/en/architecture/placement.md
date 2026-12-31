---
spec_version: v2.0
---

# Choosing local or shared computation

Concept ID: `PLAN-COMPUTE-PLACEMENT`

**Design proposal.** Computing twice can cost less than computing once and delivering to two consumers. For example, both executors can calculate the spread locally while subscribing to a single producer of a price range over many bars. An author submits one strategy definition that consumes both results.

## Who decides what?

Compare placements only for consumers admitted by the [reuse contract](computation.md). The execution planner makes a pure choice from the fixed inputs below. The runtime applies it and reports new observations. No remote planning call is required per quote.

| Input | Contents |
| --- | --- |
| Computation and consumers | Subgraph, build, context, actual input lineage, observation order, delivery requirements and read permissions per consumer |
| Load envelope | Hosts and connections, market and strategy counts, input rate and bursts, memory, queue and recovery limits |
| Service requirements | Decision or send deadline per consumer, allowed miss rate, freshness, required events and precision |
| Evidence | [Matched runs on identical inputs](../verification/replay.md), expiry, cost rates and policy version, current plan and switch history |

The plan chooses **where to produce pure results and how to deliver them to each consumer**. Private order state, strategy decisions, ledger reservations and send authority stay with their owners. Record the placement ID separately from logical graph identity. Recheck reuse eligibility if the build or computation semantics change.

The planner returns one of three choices. Keep the current plan, prepare a specified replacement, or hold with reasons. Approval scope and applied state are separate inputs. Record a selected replacement as current only after the runtime commits the handoff.

### Execution regions and synchronization

An execution region groups work one owner can process in a defined order. In [both modes](architecture.md), record the following at submission. Avoid a queue per node. Adjacent pure operations without a required wait may share one region using direct calls.

| Question | Plan evidence |
| --- | --- |
| What runs where? | Host, process, call mechanism, pure operations and affected dependencies per trigger, input positions to freeze |
| Who orders updates? | Writer and generation for each mutable state, conflicting resources, application order and reasons to require confirmation from another owner |
| What must wait? | Prerequisites and deadlines per consumer, queue capacity, wait bound and saturation action at handoffs, completion position, recovery source and covered failure scope |

The first candidate normalizes market input and checks order, then freezes inputs, updates affected dependencies and evaluates the strategy through direct calls in one executor. Conflicting account resources still require [reservation and dispatch checks](execution.md). Measure even same-host interprocess transfers separately. Avoid global ordering across unrelated accounts or markets.

The [market data reception plan](../contracts/market_data.md) specifies paths per symbol, group placement and eligibility for sharing subscriptions.

## Which computations can be compared?

A publication selected by [TagQuery](computation.md) is a plan input. Exclude independent recomputation when the consumer lacks access to the source or authority to reconstruct the same version. If a producer must keep running regardless of a new subscriber, include it in both plans. Separate incremental delivery, retention and recovery costs from total cost. Recheck affected candidates when subscriber membership or resolution version changes.

Where independent execution is permitted, first compare **local incremental computation** with in-process sharing. Measure remote sharing when common work still repeats and consumer delivery requirements align. A path without sharing need not manage remote producers or placement transitions.

Two consumers reading the same 60 bar versions every 50ms for 60 seconds evaluate the bar range 2,400 times with full recomputation, twice independently with empty caches and once when shared. Warm caches require 0 additional evaluations in both cases. These counts cover only the bar range. Process every required quote. After verifying the [first subscription](../contracts/first_run.md), add another consumer of the same feature to compare actual savings and recovery costs.

## Candidate generation and elimination

1. Group pure operations from their common inputs up to the first consumer-specific branch. Where permitted, compare independent local execution with a single in-process calculation and subscription to a separate producer. A tight-deadline consumer can stay local while others share.
2. C replays at a different cutoff and starts outside the group shared by A and B. If A requires every quote, a latest-snapshot plan cannot serve A. Under the same conditions reject any candidate that changes authority, the frozen input scope, observation order, numeric results or rejection reasons. Evaluate delivery time differences against consumer deadlines in the next step.
3. Check deadline miss rate, queue wait, recovery after bursts and resource limits **per consumer**. Eliminate plans with missing required inputs, persistent backlog or a missed consumer budget, regardless of savings for others. Include waits for shared results in latency.
4. Compare complete plans on the same host, inputs and load. Count savings from overlapping subgraphs once. Remeasure the combined plan after composing individual changes.

Take the spread and the price range over 60 bars from the [SDK example](sdk.md). If independent, in-process shared and remote shared execution are feasible for each, the two operations yield nine combinations. Exclude operations that depend on strategy-specific inventory. When pruning larger graphs, keep the permitted control and current plan in the comparison record and mark untested combinations as unverified. The choice is scoped to the plans actually compared.

**Separate waiting for results from reusing buffer slots.** Slow B can pin a shared buffer even if A never waits for B’s results. Track each reader’s position and wait limit.

- If B exceeds its limit, block new exposure for B. Isolate delivery only if recovery is possible past its last acknowledgement. Isolation grants no new source access.
- Never overwrite required input. Apply upstream backpressure when space runs low. If continuity cannot be guaranteed, block affected new exposure and follow [gap recovery](time.md). Block A too if its deadline or continuity cannot be assured.

Without measurements, begin isolated replay with a permitted local control or a direct subscription to the required publication. If low latency is required and no candidate has valid evidence, return `unqualified` with reasons. Local execution needs evidence too.

For route changes check [overlap and recovery capacity](network.md) and include [observation and transition costs](../verification/network_cost.md).

## Will the switch pay for itself?

For each equal-length window, price resource consumption across the entire plan. Freeze rates in a common cost unit before evaluation. If rates are missing, report raw usage and refrain from cost-driven switching. Use the same `K` windows and horizon `H` for all candidates, with nonnegative costs and rates.

```text
cost(P, i) = cpu_ms × r_cpu + network_MB × r_net
           + memory_MB_seconds × r_mem + storage_IO_MB × r_io
saving(i)  = cost(current, i) − cost(candidate, i)
gain       = H × min(saving(1), …, saving(K)) − switch_cost − margin
```

- CPU includes computation, serialization, copying and coordination across producers and consumers. Storage I/O includes regular checkpoints. Queue wait is judged separately at the feasibility step.
- `K` counts recent matched valid windows. `H` counts future windows expected under the same load and consumer set, bounded by remaining evidence and plan validity. The minimum is a conservative selection rule with no statistical coverage claim.
- `switch_cost` covers incremental one-time restoration, warmup, parallel computation and handoff costs. The `margin` absorbs measurement uncertainty and discourages oscillation. Warmup load must also fit the limits.
- **With a qualified current plan**, wait for the minimum residence time, then maximize gain among candidates with `gain > 0`. Fix `K` and minimum residence time in policy beforehand. Stay if windows are insufficient, the horizon is unclear or gain is zero.
- **At startup or when the current plan is ineligible**, minimize `H × max(cost) + setup` among qualified candidates. Setup covers the one-time work needed from the current state. With insufficient comparative evidence prefer a qualified local path, then follow the previously approved fallback order. Hold if there is no qualified alternative. Break ties by fewer boundary crossings and then sorted plan ID.
- Expired evidence, consumer departure, out-of-range load or a deadline violation trigger immediate review. While subscribers remain, keep publication ownership until handoff or safe suspension. An ineligible path has no minimum residence time. If the replacement is unready, withhold affected decisions and have the [executor](execution.md) block new exposure.

### Two strategies, different outcomes

These are **illustrative assumptions**. The current local plan is qualified and has met minimum residence time. Hold other placements fixed in each row. Use one-second windows, `K=3`, `H=10`, switch cost 50, margin 30 and rates `(10, 20, 1, 5)` in formula order. For the long-history feature, first-window local usage `(16, 0, 10, 0)` costs 170 and shared usage `(10, 1, 20, 2)` costs 150.

| Candidate | Paired savings | Net gain | Outcome |
| --- | --- | ---: | --- |
| Share spread remotely | −40, −38, −39 | −480 | Keep local |
| Share long-history feature | 20, 18, 22 | 100 | Share if both consumers meet deadlines |
| Share the same feature over a congested path | 20, 18, 22 | Excluded | B exceeds its allowed miss rate |
| A will stop in two windows | 20, 18, 22 | −44 | Stay local with `H=2` |

## Sensitivity to candidate pruning and savings estimates

### Exhaustive control on small graphs

With independent L, in-process sharing I and remote sharing R for each operation, `n` operations yield at most `3ⁿ` simple combinations. On small graphs enumerate all combinations and check authority, inputs, deadlines, backlog and recovery on each complete plan. Include the local control in this experiment because independent computation is allowed. Stopping after trying only single-operation changes can miss interactions.

This **separate arithmetic example** assumes constant costs per window for two operations. Rows are the first operation, columns the second. LL is current.

| First / second | L | I | R |
| --- | ---: | ---: | ---: |
| L | 170 | 163 | 150 |
| I | 172 | 140 | 136 (B misses deadline) |
| R | 210 | 200 | 180 |

Of 9 plans, 8 qualify and II at 140 is cheapest. Trying single changes from LL checks 5 plans including LL. It misses 3 eligible plans and chooses LR at 150, spending 10 extra per window. IR at 136 fails B's deadline. When exhaustive results are unavailable on large graphs, missed counts and distance from optimum are unmeasured.

Record generated, rejected and evaluated plan IDs, missed eligible plans, cost gap to best, search time and peak memory. [Rerun the selected combination on the same strategy](../verification/replay.md) to check actual costs and deadlines. Charge search resources against savings and mark untested plans unverified.

### Does one cost spike change the choice?

Compare the minimum with the prespecified lower 20th percentile of savings, rank `ceil(0.2 × K)`. Assume `H=10`, switch cost plus margin 80, and all candidates eligible.

| Observed savings | Gain with minimum | Gain with lower 20th percentile |
| --- | ---: | ---: |
| K=10, one −2 and nine 18 | −100 | 100 |
| K=5, one −2 and four 18 | −100 | −100 |
| K=10, two −2 and eight 18 | −100 | −100 |

Under matched load vary `K`, spike count and timing of consumer departure. Each policy sets `H` using only evidence available at decision time. In separate subsequent windows compare realized duration, selections, switch count, per-consumer violations and realized net savings. Subtract actual selected path cost and incremental search and switch costs once each from the matched control. Exclude the decision margin from actual spending. Reassess immediately if departure changes the load envelope. Adoption of either estimator awaits these trials.

### Independent inputs and observation scope

The [placement controls](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/placement.json) compare independent, in-process shared and remotely shared spread and 60-bar range. When required consumer B stops at 2, positions 3 through 6 occupy four slots. Check recoverability from 3 before receiving 7. If only the optional observer stops, writing through 8 retains 5 through 8. Excluding acknowledged positions 1 and 2 leaves positions 3 and 4 lost. Slow feature columns are revision, reference time, observation time, application position, expiry and value. Include the application position and exclude expiry. Only the explicit fallback control uses 9.

Keep the arithmetic cost table separate from measurements. The lower quartile in the [load control](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_load.json) checks a separate 16-window example. Use the lower 20th percentile above for switching comparisons. A simulated remote boundary cannot qualify a remote deployment.

## Apply each decision once during handoff

1. Warm up the new plan without send authority. Compare values, readiness and reasons at identical input positions. On failure, discard the new plan and recheck the existing plan's eligibility.
2. Record the last committed result position `k` and new generation per consumer. For multiple inputs, pin a vector of input positions and trigger order. Deliver through `k` on the old path and from its successor on the new path. Only one path may publish decisions for that consumer at a time.
3. Check generation, position and fingerprint. Record positions even for decisions producing no output. Stop and reconcile on gaps or mismatches. Returning to a prior placement also starts a **new generation** from the last committed position.
4. Switching paths does not renew activation or extend expiry. Request [world review](../contracts/core_loop.md) when moving outside the approved placement envelope.

If B has applied through 41 when moving from generation 3 to 4, the new path's 41 is for comparison only. Block 42 from the old generation and apply only the new generation's 42. If 43 arrives first, wait for recovery of 42. A checks its own committed position independently.

Record input fingerprint, consumer set, elimination reasons and windows by candidate, rate and budget versions, computed gain, selected plan ID and handoff position. This record should reproduce both the choice and the first divergence.

## Checking per-consumer handoffs in recordings

The [handoff inputs and expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/placement_handoff.json) use consumer order for one common subgraph. Each position selects independent computation (L), in-process sharing (I) or remote subscription (R). The earlier table uses operation order. Computation and reading follow the [reuse contract](computation.md). Also check [operator journal sizes and recovery after refusal](../verification/services.md).

- Pin input set, load, versions of policy, rates, membership, rights and allocation, and the approved envelope. Per-consumer limits cover deadline, allowed misses, age, wait and burst recovery time. Record required position, elapsed time including waits, age and wait per sample, then final backlog and recovery time. Durations are in μs. Use common window indices for costs and switch events. Evidence and approval expire at the start of their expiry window.
- Price resource windows at common rates only for eligible plans. If rates are absent, keep the qualified current plan or choose a permitted recovery path. Hold if no candidate qualifies. Reject RR despite its lower cost because B’s input 40 misses the 12 μs deadline.
- The supplied age of the current plan is its residence at the first event. Add elapsed windows and reset to zero on an actual switch. The effective horizon `H` set at assessment continues to elapse during warm-up. If the commit window changes, record a fresh choice for the remaining horizon using the same candidates and costs. If the horizon is exhausted or the selected plan changes, drop the preparation with `review_required`. Keep publishing only while the old plan remains eligible. A different candidate needs its own preparation.
- Each decision row carries an ordinal, ordered source versions, positions and content fingerprints, readiness and a value or refusal reason. Record transitions without output too. Warmup must match the new generation and the entire current row. Only the existing plan may publish until all changing consumers confirm. Withhold publication if it is ineligible. Require review on changed versions. Expiry or handoff cannot extend activation. This recording grants no external execution permission or measured qualification.
- Limit publication to the approved set of sources and revisions. The same source, revision and position must retain its observed fingerprint whenever reused. On violation withhold the row and suspend publication. Reconcile before opening a new recording for review.
