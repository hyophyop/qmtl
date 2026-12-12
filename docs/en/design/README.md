# Decisions and open questions

Contracts on the [design map](../index.md) draft the behavior expected from a new implementation. `v2.0-draft` identifies a design revision. Release, approval and measurement records are separate.

## Current basis for decisions

| Kind | Current position | Evidence for a change |
| --- | --- | --- |
| Final retirement | The previous full Rust port was [discontinued](https://github.com/hyophyop/qmtl/issues/2018). | Rust SDK support and compiler comparisons do not reopen the port. |
| Provisional language decision | Use Haskell for the core, LiquidHaskell for verification and Python and Rust as initial public SDKs. Give weight to ordinary external effects being visible in the type of a pure transition. | Compare [language enforcement](../verification/assurance.md), user operation coverage, proof benefits on the same function, build and invocation costs and actual load. |
| Runtime composition | [Two modes](../architecture/architecture.md) share service implementations and submission paths. Separate local startup from connections to deployed services to reduce duplicate implementation. | Check [common behavior](https://github.com/hyophyop/qmtl/issues/2110) and environment-specific recovery evidence separately. |
| Initial product goal | Discover and reuse published quotes through [collection and analysis DAGs in two submissions](../contracts/first_run.md). Use the same rules for subscriptions to published features. | Check initial setup effort and [independent expectations](../verification/replay.md) in both SDKs and modes. |
| Contracts to preserve | Define a strategy once, preserve causal observations, isolate world evaluations and grants, and retain account limits and attribution. | Identify affected consumers, concrete before-and-after expectations and approval scope. |
| New proposals | Preserve explicit subscriptions and choose automatic sharing of pure operations after checking lineage, consumer requirements and cost. The executor applies world decisions and rechecks before dispatch. | Use the paired trials below to locate first divergences and measure costs. Record adoption, revision or rejection. |
| Support evidence | This draft grants no approval or verified operating range for the new implementation. | Link results from actual builds, raw records, applicable loads and expiry conditions to [implementation coverage](../architecture/implementation_traceability.md). |

Only the [computation contract](../architecture/computation.md) defines computation identity. The [product contract](../contracts/core_loop.md) defines common submission, promotion and suspension rules. The [first run](../contracts/first_run.md) defines success for the initial data workflow. Maintain operational procedures separately once a build and operating authority are specified.

## Scope narrowed by counterexamples

| Status | Decision and rationale |
| --- | --- |
| Incorporated into the draft | Pure computation may finish after source inputs freeze. Check independent external availability, decision deadline and final dispatch authority separately. |
| Rejected | Cumulative proportional floors with fixed-order remainders can reduce prior attribution on an additional fill. Overall decision p99 alone cannot establish required-send latency or omissions. |
| Bounded check | A unit sequence fixed before dispatch respected monotonicity, caps and split invariance on small request vectors. Actual ledger and refinement checks remain outstanding. |
| Control and holds | Test separate orders first. Hold joint orders pending evidence on partial revocation and priority, and internal netting pending evidence on paired transfers and recovery. |
| Proposals for trials | Compare full and incremental computation, central and delegated reservations, exhaustive and pruned search, and savings estimators on the same submission and load. |

## Order for resolving open questions

| Review area | Decision | Evidence needed |
| --- | --- | --- |
| [End-to-end example #2121](https://github.com/hyophyop/qmtl/issues/2121) · [Documentation map #2122](https://github.com/hyophyop/qmtl/issues/2122) | Can we explain a normal run and a run with overlapping faults? | Records from input to attribution, consistent source, translation and evidence links |
| [Composition #2106](https://github.com/hyophyop/qmtl/issues/2106) · [First use #2114](https://github.com/hyophyop/qmtl/issues/2114) | Can users start and recover the same path without managing services themselves? | Owned resources, initial readiness and restart records, tag changes, history handoff and holds on connection failure |
| [Sharing #2123](https://github.com/hyophyop/qmtl/issues/2123) | How should the [placement proposal](../architecture/placement.md) set rates, windows and margin? | Search costs and selection loss from pruning, realized savings for minimum and lower quantile under spikes and consumer departure |
| [Time #2124](https://github.com/hyophyop/qmtl/issues/2124) · [Verification #2125](https://github.com/hyophyop/qmtl/issues/2125) | Which [closed bar](../architecture/time.md) should be allowed by default and which properties need proofs? | Delayed arrivals and boundary counterexamples, [specification and proof comparisons](../verification/assurance.md) on identical functions and mutations |
| [SDK #2126](https://github.com/hyophyop/qmtl/issues/2126) | Which [initial operations](../architecture/sdk.md) and user functions should run? | Independent A, B, B1 and M expectations in both SDKs, restarts, timers, market delays and dispatch records for identical definitions |
| [Authority #2127](https://github.com/hyophyop/qmtl/issues/2127) | How quickly must [executors](../architecture/execution.md) apply revocations and how should reservations be delegated? | Fills during B revocation, cost of reduction, full cancellation and separate orders, limit contention and recovery reconciliation |
| [Performance #2128](https://github.com/hyophyop/qmtl/issues/2128) · [User outcomes #2129](https://github.com/hyophyop/qmtl/issues/2129) | Which deadlines can we support at a given strategy count, market count and rate? | [Three verdicts](../verification/replay.md), unissued, incomplete and blocked commands by type, GC and distributions for recorder and socket endpoints |
| [Contribution #2130](https://github.com/hyophyop/qmtl/issues/2130) | Which netting, attribution and reallocation policies should we adopt? | [Reconciliation and exclusion replays](../architecture/portfolio.md) and ranking sensitivity to costs, latency and fills |

## Tracing one proposed change

Consider whether `TIME-OBSERVATION` should allow a bar exactly 62 seconds old. Write independent expectations for 61.999, 62 and 62.001 seconds. Changing an inclusive boundary to an exclusive one changes only the middle case from ready to unavailable. A required missing input also blocks new orders from that decision.

Test the two alternatives separately before approval. On approval record the decision owner, scope and contract version and update Korean and English together. Bind input selection, SDK expectations, reuse keys, checked function and replay results to that version. The 62-second policy remains illustrative.
