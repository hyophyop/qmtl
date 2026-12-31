# Decisions and open questions

**Phase 2 complete · design revision `v2.0`** — The product owner approved D1–D5 on 2026-12-13. The tag `next-design-v1` marks that baseline. The [design map](../index.md) review then covered 25 issues across two epics and 137 acceptance criteria in 23 children. Counts exclude epic links and subsequent refinements.

- **Final retirement** — The [previous full Rust port](https://github.com/hyophyop/qmtl/issues/2018) is discontinued. The Rust SDK and language comparisons continue.
- **Existing direction** — Both modes use the same real services and submission path. Python and Rust remain the provisional choices for the first public SDKs.
- **Approval scope** — The contracts below fix observable outcomes and prohibited transitions for the new implementation. The linked sources own the rules. Six implementation hypotheses and operating budgets remain open. Update [implementation coverage](../architecture/implementation_traceability.md) from build and execution evidence.
- **D2 follow-up design** — [Strategy authoring and submission](../contracts/strategy_authoring.md) connects basic use and direct composition to the same [Haskell validation boundary](../architecture/sdk.md). Preserve D1–D5 and existing wire rules. See the package checks for [world submission](../verification/world_submission.md) and [composition and recovery](../verification/composition.md). General execution requires separate verification.
- **M10 extension** — [Multiple WebSockets](../contracts/market_data.md) apply the observation rules across connections. Channel coverage and latency gains await verification.
- **M11–M13 proposal** — Preserve observations and authority across [route changes](../architecture/network.md). Adopt techniques only where [overhead and rollback](../verification/network_cost.md) have been tested.
- **Exploratory review** — [Contract and market rule interpretation](contract_rules.md) compares examples and alternatives. Adoption and implementation are deferred.

## Why Haskell and LiquidHaskell

Our provisional choices for the first implementation are **Haskell** for the core and **LiquidHaskell** for checking critical invariants. We first compared [what each language rejects by default](../architecture/design_principles.md), then assessed which guarantees we could add to the same transition function.

1. **Replayable decisions** — Ordinary clock and environment reads introduce `IO` into a Haskell function's result. The [executor](../architecture/architecture.md) can record external values and their application order, then pass them to a pure function, giving replay the same inputs.
2. **Combining values from one cut** — Q41 and Q42 are distinct observations even when both spreads are five ticks. A [fresh type marker for each cut](../architecture/semantic_types.md) lets the compiler reject code that mixes derivations from different cuts within the validated boundary.
3. **Relations between values** — Remaining and used capacity can both be integers yet fail to sum to the limit. Specifying that relation on the same function let LiquidHaskell detect an extra unit of capacity.

In the [four-language experiments](../verification/assurance.md#haskell-rust-elixir-roc), Roc rejected hidden effects and missing revocation branches by default. Rust rejected a second move of a grant and, with additional type design, mixed cuts. In the Roc example both runtime cut IDs had the same type and required an explicit comparison. In Rust and Elixir, changing only an environment variable changed the decision for identical inputs.

We chose Haskell because we can apply the three checks above to one transition function in stages. Making omitted branches a build error requires a separate compiler option. [Core verification](../verification/progress.md) measured D3 build, property trial and plugin recheck costs separately.

Roc remains a candidate for user operations on frozen inputs and Elixir [OTP supervision trees](https://hexdocs.pm/elixir/Supervisor.html) a reference for isolating collector failures. Neither language is a dependency of the first implementation. Use additional faults detected and maintenance cost on D3 closed-bar selection to decide how far to extend proofs. Evaluate deadlines and recovery in [trials of the same strategy](../verification/replay.md).

## Approved product decisions

D1 and D2 define the first research run and initial operations. D3 applies to execution and replay. D4 and D5 govern granting and blocking live authority. Design approval grants no live authority.

| Decision and issues | Approved behavior and source | Rationale |
| --- | --- | --- |
| **D1 First milestone** [#2114](https://github.com/hyophyop/qmtl/issues/2114) · [#2110](https://github.com/hyophyop/qmtl/issues/2110) · [#2120](https://github.com/hyophyop/qmtl/issues/2120) | Both SDKs must submit [two DAGs](../contracts/first_run.md) and recover from failures on the real `pseudo-distributed` path. Qualify both modes after all four combinations and assess trading decisions separately by replaying [B1](../architecture/sdk.md) on quotes, fills and timers. | Requiring all four combinations at once ties local usability checks to deployment. Python alone can hide language-dependent assumptions. |
| **D2 Initial SDK operations** [#2126](https://github.com/hyophyop/qmtl/issues/2126) | The initial SDKs must provide [versioned built-ins](../architecture/sdk.md) for publication, QuestDB storage, fixed TagQuery subscriptions, tick subtraction and a trailing three-event mean. Then exercise state, triggers and one registered user operation with the same strategy across paths. | Arbitrary callbacks can hide clocks, external state and language calls. Built-ins alone cannot establish expressiveness for custom strategies. |
| **D3 Default closed bar** [#2124](https://github.com/hyophyop/qmtl/issues/2124) · [#2125](https://github.com/hyophyop/qmtl/issues/2125) | The default must require the [last scheduled close](../architecture/time.md) on the declared calendar. Allow an older bar only with explicit fallback and maximum age. Exclude inputs lacking receipt or finality evidence. | At 10:01:02 without the 10:01 bar, the default waits. An explicit ≤62 s policy admits the 10:00 bar. This permits more decisions using data from a different interval. |
| **D4 Live promotion** [#2129](https://github.com/hyophyop/qmtl/issues/2129) · [#2130](https://github.com/hyophyop/qmtl/issues/2130) | Automate evaluation, simulation and nomination. Operators must [explicitly approve](../contracts/core_loop.md) initial live use or expansion. Separate author and approver by default for institutions. | This adds a step compared with automatic promotion and prevents grants carrying to new builds, accounts or risk scopes. Research DAGs require no trading approval. |
| **D5 Revocation boundary** [#2127](https://github.com/hyophyop/qmtl/issues/2127) · [#2128](https://github.com/hyophyop/qmtl/issues/2128) | Use [time-bounded grants](../architecture/execution.md). Executors must block new exposure when they apply revocation or the grant expires, whichever comes first. Require specific evidence for policies demanding immediate blocking at world commit. | This can avoid a remote check per order but allows sends between commit and application. Hold new live exposure when the permitted gap is unspecified or cannot be bounded. |

**Set budgets separately.** Roughly 50 ms is the interarrival interval for one Predict quote stream. Before qualification the operator specifies required events, market count and load, decision and send deadlines, allowed miss rates, overload recovery time and the permitted revocation gap. Measurements identify where those requirements hold. Trials without targets remain exploratory.

**Low-latency refinement after approval** — D1–D5 stand. Both modes require evidence of [ownership and waits](../architecture/placement.md), [recovery before dispatch and delayed amendments](../architecture/execution.md), and [action deadlines and failure trials](../verification/replay.md) for qualification. Start with local direct calls as the control. Queue, IPC and storage choices, process count and latency targets remain open. Quote sample checks alone cannot establish [live readiness](../contracts/core_loop.md).

## Domain contracts independent of environment

[#2121](https://github.com/hyophyop/qmtl/issues/2121) explains decisions, permitted actions and ledger outcomes for one submission on the same observation history. Keep [semantic types](../architecture/semantic_types.md) and [decision-to-command transitions](../architecture/decision_algebra.md) independent of placement.

| Issue and source | Adopted design contract | Evidence required in implementation or review |
| --- | --- | --- |
| [#2122](https://github.com/hyophyop/qmtl/issues/2122) [Traceability](../architecture/implementation_traceability.md) | Use one source and owner per question. Separate design, approval and support. | Trace one change across expected outcomes, both locales, affected consumers and actual evidence. |
| [#2123](https://github.com/hyophyop/qmtl/issues/2123) [Computation](../architecture/computation.md) | Distinguish operation, graph, build, result and state. Subscription is independent of automatic sharing. | Exercise swapped ports, fixed and following membership, revocation, producer changes and placement costs. |
| [#2124](https://github.com/hyophyop/qmtl/issues/2124) [Time](../architecture/time.md) | Separate source freeze, derived completion, decision deadline and dispatch check. | Check Q41 and Q42, late independent inputs, bar boundaries and history handoff. |
| [#2125](https://github.com/hyophyop/qmtl/issues/2125) [Assurance](../verification/assurance.md) | Check acceptance of valid inputs and rejection of invalid states. | Compare language defaults, added type design and proof effects per mutation. |
| [#2126](https://github.com/hyophyop/qmtl/issues/2126) [SDK](../architecture/sdk.md) | Define a strategy once and preserve its meaning in replay and execution. | Check triggers, recovery, user operations and unsupported cases for A, B, B1 and M in both SDKs. |
| [#2127](https://github.com/hyophyop/qmtl/issues/2127) [Execution](../architecture/execution.md) | The world owns grants, the venue executor owns dispatch and the ledger owns reservations. | Check revocation after reservation, cancellation during expiry, fills, replacement and concurrent claims. |
| [#2128](https://github.com/hyophyop/qmtl/issues/2128) [Replay](../verification/replay.md) | Judge preservation of required events, backlog recovery and deadlines separately. | Count missing, unfinished and justifiably blocked sends against expected sends and measure latency by type. |
| [#2129](https://github.com/hyophyop/qmtl/issues/2129) [Submission](../contracts/core_loop.md) | Separate evaluation, approval, readiness, dispatch and fills. | Inspect stage, restrictions, obligations and resumption evidence after gaps, stops and restart. |
| [#2130](https://github.com/hyophyop/qmtl/issues/2130) [Ledger](../architecture/portfolio.md) | Preserve parent limits and confirmed attribution. Separate reconciliation from exclusion trials. | Test two claims of 6 against 10, split and duplicate notices, corrections and unknown fills. |

## Shared contracts for both runtime modes

[#2106](https://github.com/hyophyop/qmtl/issues/2106) exercises those expectations on real services. Report local submissions, remote connections, single-host restart and multi-host handoff separately.

| Issue and source | Adopted design contract | Evidence required in implementation or review |
| --- | --- | --- |
| [#2107](https://github.com/hyophyop/qmtl/issues/2107) [Services](../architecture/architecture.md) | Separate action support, mode and world grants. | Missing storage capability holds affected actions without silent fallback. |
| [#2108](https://github.com/hyophyop/qmtl/issues/2108) [Submission](../contracts/core_loop.md) | Retries add no effects. Separate acceptance, commit, propagation and reconciliation. | Check current actions after lost replies, conflicts and reconciled revocation. |
| [#2109](https://github.com/hyophyop/qmtl/issues/2109) [Services](../architecture/architecture.md) | Distinguish liveness from readiness. | Check configured targets and diagnostics during dependency failure. |
| [#2110](https://github.com/hyophyop/qmtl/issues/2110) [Replay](../verification/replay.md) | Preserve decisions and rejection reasons for identical inputs, order and grants. | Check two SDKs × two modes against independent answers. Matching errors fail. |
| [#2111](https://github.com/hyophyop/qmtl/issues/2111) [Services](../architecture/architecture.md) | Isolate session connections, grants and tasks. | Restart one session and check the peer subscription and caller loop. |
| [#2112](https://github.com/hyophyop/qmtl/issues/2112) [Services](../architecture/architecture.md) | Release only owned resources and retain resume positions. | Check leaked ports and processes after concurrent starts and cancellation. |
| [#2113](https://github.com/hyophyop/qmtl/issues/2113) [First run](../contracts/first_run.md) | Provision the real sample path and QuestDB. | Distinguish published and contiguous readable positions during storage lag. |
| [#2114](https://github.com/hyophyop/qmtl/issues/2114) [First run](../contracts/first_run.md) | Store, discover and compute in two research submissions with trading blocked. | Expect 20 spreads and 18 means after deduplication. Hold on gaps or conflicts. |
| [#2115](https://github.com/hyophyop/qmtl/issues/2115) [Time](../architecture/time.md) · [Storage](../architecture/architecture.md) | Separate durability, delivery and application evidence per action. | Reconcile positions after duplicates, conflicts, gaps and producer handoff. |
| [#2116](https://github.com/hyophyop/qmtl/issues/2116) [Replay](../verification/replay.md) | Treat production components on one host as a test environment. | Compare startup, storage cost and recovery on the same fixture. |
| [#2117](https://github.com/hyophyop/qmtl/issues/2117) [Execution](../architecture/execution.md) | Retain unresolved obligations and hold decisions on partially applied fills. | Check two worlds for 2 available after a duplicate fill and 5 after confirmed cancellation. |
| [#2118](https://github.com/hyophyop/qmtl/issues/2118) [Services](../architecture/architecture.md) | Remote authentication failure cannot switch to local services. | Check external state and service lifetimes after reconnect and exit. |
| [#2119](https://github.com/hyophyop/qmtl/issues/2119) [Replay](../verification/replay.md) · [Ownership](../architecture/architecture.md) | Fence prior generations of publication, dispatch and limit use. | Record recovery time and outstanding discrepancies after partitions, migrations, rollback and restore. |
| [#2120](https://github.com/hyophyop/qmtl/issues/2120) [First run](../contracts/first_run.md) | Keep one path from project creation to run lookup and recovery. | Measure time and manual work to first mean and first diagnosis from an installed package. |

## Hypotheses to test during implementation

First locate any divergence from independent expectations in [replay trials](../verification/replay.md). Exclude candidates that lose required events, violate grants or exceed limits before comparing costs. Recheck affected evidence after [placement](../architecture/placement.md) or build changes.

| Comparison | What to vary under common conditions | When to adopt or defer |
| --- | --- | --- |
| Automatic sharing [#2123](https://github.com/hyophyop/qmtl/issues/2123) | Compare with independent incremental work when source reads and recomputation are authorized. For required publications measure marginal cost against direct subscription. | Merge only for net savings including switch, recovery and delivery while preserving lineage and deadlines per consumer. |
| Plan search [#2123](https://github.com/hyophyop/qmtl/issues/2123) | Compare exhaustive and pruned search on small graphs. Test minimum savings versus a preselected low quantile under spikes and departures. | Bound search time, memory, cost gap, switches and realized savings. Claim no optimum outside the tested set. |
| Language and proofs [#2125](https://github.com/hyophyop/qmtl/issues/2125) | Start with closed-bar selection. Compare property tests and the same function with and without proof. Include valid code, mixed observations, hidden effects and faulty specifications. | Separate language enforcement, extra type design, tools and runtime checks. Expand proof coverage where added detection and maintenance cost justify it. |
| Execution plan [#2126](https://github.com/hyophyop/qmtl/issues/2126) · [#2128](https://github.com/hyophyop/qmtl/issues/2128) | Compare full and incremental work, local builds, language crossings and workers on one submission. Separate warmup from per-event copies, deferred work, allocation, GC and recording. | Check decisions, rejections and recovery first. Test deadlines under sustained load, bursts and multiple markets. Qualify only measured builds and loads. |
| Reservations [#2127](https://github.com/hyophyop/qmtl/issues/2127) · [#2117](https://github.com/hyophyop/qmtl/issues/2117) | Compare a single ledger owner with precharged delegation under contention, lost replies, revocation and handoff. | Compare latency, conflicts and stranded capital only for plans that preserve parent limits and obligations. Never reassign unconfirmed recalls. |
| Orders and attribution [#2127](https://github.com/hyophyop/qmtl/issues/2127) · [#2130](https://github.com/hyophyop/qmtl/issues/2130) | Compare partial revocation and late fills on separate and combined orders. Test internal netting separately from holding or redistributing released capital in exclusion replays. | Defer combined orders pending priority, cancellation cost and attribution checks. Defer netting pending paired transfer and recovery evidence. Keep exclusion effects conditional on assumptions. |

### Scope narrowed by counterexamples

| Status | Decision and rationale |
| --- | --- |
| Adopted in the contract | Pure computation may finish after source inputs freeze. Check independent external availability, decision deadline and final dispatch authority separately. |
| Rejected | Cumulative proportional floors with fixed-order remainders can reduce prior attribution on an additional fill. Overall decision p99 alone cannot establish required-send latency or omissions. |
| Bounded check | A unit sequence fixed before dispatch respected monotonicity, caps and split invariance on small request vectors. See the [verification record](../verification/progress.md) for conservation and refinement scope and the [paper exercise](../verification/campaign.md) for ledger attribution and open operational hypotheses. |
| Control and holds | Test separate orders first. Hold joint orders pending evidence on partial revocation and priority, and internal netting pending evidence on paired transfers and recovery. |

## Tracing a decision through verification

Before D3 the default was open when the 10:01 bar had yet to arrive at 10:01:02. [`TIME-OBSERVATION`](../architecture/time.md) now requires an unavailable result by default. The control admits the 10:00 bar only under explicit fallback up to 62 seconds. The limit is a parameter of this example.

On migration include the policy in the [SDK](../architecture/sdk.md) graph and recheck [reuse eligibility](../architecture/computation.md). If the original policy cannot be recovered, applying the new default does not reproduce the historical decision. Link independent expectations and actual results for both policies separately in [specification checks](../verification/assurance.md) and [replay trials](../verification/replay.md).
