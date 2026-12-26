---
spec_version: v2.0
---

# Design and implementation evidence

These **independent expectations** guide verification of [approved design revision `v2.0`](../design/README.md). Trace D1 through `CONTRACT-FIRST-RUN` and `CAP-RUNTIME-MODES`, D2 through `SDK-STRATEGY-IR`, D3 through `TIME-OBSERVATION`, D4 through `CTRL-LIVE-PROMOTION-GOVERNANCE` and D5 through `EXEC-RESERVATION`. Attach code, tests, builds and run records to those rules. See the [verification record](../verification/progress.md) for stage results and limits.

## First cases to check

| Source of rules | Initial check and counterexample |
| --- | --- |
| [First two DAGs](../contracts/first_run.md) · [Both modes](architecture.md) | `CONTRACT-FIRST-RUN` · `CAP-RUNTIME-MODES` — Compare [session isolation and recovery](../verification/replay.md), duplicate submissions, lookup after revocation and external resource preservation across both SDKs and modes. Separate local results from remote handoff. The [service test](../verification/services.md) covered submissions, recovery and research promotion blocking in four combinations and a Linux guest. |
| [Discovery](computation.md) · [History handoff](time.md) | `GRAPH-TAGQUERY` · `TIME-HISTORY-HANDOFF` — Check mixed match modes, membership changes, the gap at 12 and history overlap against [independent cases](../verification/replay.md). |
| [Language choice](design_principles.md) | `PRIN-LANGUAGE-GUARANTEES` — [Isolated examples in four languages](../verification/assurance.md#haskell-rust-elixir-roc) compared external reads, omitted revocation, duplicate grant use and mixed cuts. LiquidHaskell caught the capacity error. Rebuild valid and faulty transitions in the actual core and start verification with D3 closed-bar selection. |
| [Principles](design_principles.md) · [Capabilities and owners](architecture.md) | Combining computations leaves reservation and dispatch ownership intact. |
| [Semantic types](semantic_types.md) · [Time](time.md) | `SEM-CAUSAL-STREAM` · `TIME-OBSERVATION` — Distinguish the spread computed after the Q41 cut from an independent feature. Compare deadline equality and overrun, Q42 contamination and revocation. |
| [SDK](sdk.md) · [Decisions](decision_algebra.md) | `SDK-STRATEGY-IR` · `DEC-QUOTE-INTENT` — Check A, B, B1 and M bindings, fill triggers, simultaneous timers and recovered state in both SDKs. Fail on decisions using partially applied fills and on injecting historical fills into a simulation of a changed strategy with no corresponding order. |
| [Reuse](computation.md) · [Placement](placement.md) | `GRAPH-REUSE` · `PLAN-COMPUTE-PLACEMENT` — Compare missed eligible plans and selection loss to exhaustive search. Check latency and actual savings under spikes and producer handoff. |
| [Product](../contracts/core_loop.md) · [Execution](execution.md) | `EXEC-RESERVATION` · `CTRL-LIVE-PROMOTION-GOVERNANCE` — Compare outstanding obligations for separate orders, reduction and full cancellation after B revocation. In the two-world [recovery trial](../verification/replay.md), check availability and current authority before and after final cancellation. |
| [Contribution](portfolio.md) | `CTRL-REBALANCING-SCHEMA-HANDSHAKE` · `PORTFOLIO-CONTRIBUTION` — Checked the (2, 1, 2) counterexample and quantity conservation under a fixed sequence. Actual ledger attribution and exclusion replay remain unverified. |
| [Execution trials](../verification/replay.md) | `CAP-EXECUTION-ADAPTERS` · `CONTRACT-CORE-LOOP-GOLDEN-PATH` — Measure full and incremental B1 execution, GC and dispatch costs by endpoint. Detect the 500 cases hidden by overall p99 and the omission variant. |
| [Latency checks](../verification/replay.md) | `TIME-OBSERVATION` · `PLAN-COMPUTE-PLACEMENT` · `EXEC-RESERVATION` — Use `latency_path.json` to check tied arrivals, action budgets, interrupted dispatch and fills during amendment. Separate drills cover [sender crashes and guest loss](../verification/progress.md). Evaluate deadlines per workload. |

[Specification checks](../verification/assurance.md) cover functions and assumptions. [Execution trials](../verification/replay.md) cover a particular plan and load. Include untested scope in the [decision record](../design/README.md).

## Rule status

`normative-only` denotes review principles, `planned` future implementation, `partial` some linked code and `implemented` linked implementation and tests. Status is independent of contract approval. Automated checks cover only identifiers, sources, statuses and paths.

<details markdown="1">
<summary>Expand the rule IDs and authoritative files</summary>

```yaml
traceability:
  - {concept_id: CONTRACT-FIRST-RUN, source_doc: first_run.md, status: partial, code: [python/qmtl_runtime/runs.py, python/qmtl_runtime/events.py, python/qmtl/session.py, rust/qmtl-sdk/src/session.rs], tests: [tests/runtime/test_services.py, contracts/fixtures/first_run.json, scripts/sdk_conformance.py, scripts/lifetime_checks.py, scripts/mode_checks.py]}
  - {concept_id: CAP-RUNTIME-MODES, source_doc: architecture.md, status: partial, code: [python/qmtl_runtime/deployment.py, python/qmtl_runtime/gateway.py, core/Qmtl/Plan.hs, python/qmtl_runtime/owner.py, python/qmtl_runtime/layout.py, python/qmtl_runtime/snapshots.py, python/qmtl_runtime/tls.py], tests: [tests/runtime/test_services.py, contracts/fixtures/data_dag.json, tests/runtime/test_receipts.py, scripts/lifetime_checks.py, scripts/sdk_conformance.py, scripts/guest_trial.py, scripts/mode_checks.py, tests/runtime/test_snapshots.py]}
  - {concept_id: GRAPH-TAGQUERY, source_doc: computation.md, status: partial, code: [core/Qmtl/Discovery.hs, python/qmtl_runtime/runs.py, core/Qmtl/Production.hs, core/Qmtl/Subscription.hs, app/SubscriptionWire.hs, python/qmtl_runtime/subscriptions.py], tests: [test/Plan.hs, contracts/fixtures/tag_query.json, contracts/fixtures/subscription.json, tests/runtime/test_subscriptions.py]}
  - {concept_id: TIME-HISTORY-HANDOFF, source_doc: time.md, status: partial, code: [core/Qmtl/Stream.hs, python/qmtl_runtime/events.py, core/Qmtl/Publication.hs, python/qmtl_runtime/publication.py, python/qmtl_runtime/evidence.py], tests: [test/Time.hs, contracts/fixtures/first_run.json, scripts/sdk_conformance.py, contracts/fixtures/storage_handoff.json, tests/runtime/test_handoff.py, scripts/mode_checks.py]}
  - {concept_id: PRIN-LANGUAGE-GUARANTEES, source_doc: design_principles.md, status: partial, code: [core/Qmtl/Observation.hs, core/Qmtl/Bar/Eligibility.hs], tests: [scripts/check_language.sh, test/compile]}
  - {concept_id: CAP-OBSERVATION, source_doc: architecture.md, status: partial, code: [python/qmtl_runtime/evidence.py, python/qmtl_runtime/events.py], tests: [tests/runtime/test_handoff.py, scripts/mode_checks.py]}
  - {concept_id: CAP-FEATURE-EXTRACTION, source_doc: architecture.md, status: partial, code: [core/Qmtl/Strategy/Input.hs, core/Qmtl/Strategy/State.hs], tests: [tests/runtime/test_strategy.py]}
  - {concept_id: CAP-LABELING, source_doc: architecture.md, status: planned}
  - {concept_id: CAP-INFERENCE, source_doc: architecture.md, status: planned}
  - {concept_id: CAP-DECISION, source_doc: architecture.md, status: partial, code: [core/Qmtl/Strategy/Definition.hs, core/Qmtl/Strategy/State.hs], tests: [contracts/fixtures/strategy.json, tests/runtime/test_strategy.py, tests/runtime/test_decisions.py]}
  - {concept_id: CAP-EXECUTION-PLANNING, source_doc: architecture.md, status: partial, code: [core/Qmtl/Execution/Planner.hs, core/Qmtl/Strategy/Replay.hs], tests: [tests/runtime/test_decisions.py, test/Execution.hs]}
  - {concept_id: CAP-EXECUTION-STATE, source_doc: architecture.md, status: partial, code: [core/Qmtl/Execution/Account.hs, core/Qmtl/Execution/Authority.hs, core/Qmtl/Execution/Dispatch.hs, python/qmtl_runtime/dispatch.py], tests: [contracts/fixtures/dispatch_recovery.json, test/Execution.hs, tests/runtime/test_dispatch.py, scripts/dispatch_trial.py, scripts/host_loss.py]}
  - {concept_id: CAP-EXECUTION-ADAPTERS, source_doc: architecture.md, status: partial, code: [core/Qmtl/Execution/Venue.hs, app/DispatchWire.hs, python/qmtl_runtime/dispatch.py], tests: [contracts/fixtures/latency_path.json, test/Execution.hs, tests/runtime/test_dispatch.py]}
  - {concept_id: CAP-RISK-POLICY, source_doc: architecture.md, status: planned}
  - {concept_id: GRAPH-REUSE, source_doc: computation.md, status: partial, code: [core/Qmtl/Plan.hs, app/Protocol.hs, core/Qmtl/Placement/Identity.hs, core/Qmtl/Placement/Buffer.hs, core/Qmtl/Placement/Choice.hs, core/Qmtl/Placement/Pair.hs, core/Qmtl/Strategy/Features.hs, core/Qmtl/Production.hs, core/Qmtl/Subscription.hs, app/SubscriptionWire.hs, python/qmtl_runtime/subscriptions.py], tests: [test/Plan.hs, tests/runtime/test_services.py, test/Placement.hs, tests/runtime/test_placement.py, scripts/placement_trial.py, contracts/fixtures/placement.json, contracts/fixtures/subscription.json, tests/runtime/test_subscriptions.py]}
  - {concept_id: DEC-SCORE, source_doc: decision_algebra.md, status: planned}
  - {concept_id: DEC-DIRECTION, source_doc: decision_algebra.md, status: planned}
  - {concept_id: DEC-POSITION-TARGET, source_doc: decision_algebra.md, status: partial, code: [core/Qmtl/Strategy/Definition.hs, core/Qmtl/Strategy/State.hs], tests: [contracts/fixtures/strategy.json, tests/runtime/test_strategy.py, tests/runtime/test_decisions.py]}
  - {concept_id: DEC-ORDER-INTENT, source_doc: decision_algebra.md, status: planned}
  - {concept_id: DEC-QUOTE-INTENT, source_doc: decision_algebra.md, status: partial, code: [core/Qmtl/Strategy/Definition.hs, core/Qmtl/Strategy/State.hs], tests: [contracts/fixtures/strategy.json, tests/runtime/test_strategy.py, tests/runtime/test_decisions.py]}
  - {concept_id: PLAN-POSITION-PLANNER, source_doc: decision_algebra.md, status: partial, code: [core/Qmtl/Execution/Planner.hs, core/Qmtl/Strategy/Replay.hs], tests: [tests/runtime/test_decisions.py, test/Execution.hs]}
  - {concept_id: PLAN-QUOTE-PLANNER, source_doc: decision_algebra.md, status: partial, code: [core/Qmtl/Execution/Planner.hs, core/Qmtl/Strategy/Replay.hs], tests: [tests/runtime/test_decisions.py, test/Execution.hs]}
  - {concept_id: PRIN-CAPABILITY-FIRST, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-COMPOSITION-OVER-EXCEPTIONS, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-SEMANTIC-CONSTRAINTS, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-CORE-NEUTRALITY, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-EXPLICIT-BOUNDARIES, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-EXTENSION-ADDS-CONTRACTS, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-PROFILES-ARE-EXAMPLES, source_doc: design_principles.md, status: normative-only}
  - {concept_id: PRIN-RESPONSIBILITY-BEFORE-COMPOSITION, source_doc: design_principles.md, status: normative-only}
  - {concept_id: EXEC-RESERVATION, source_doc: execution.md, status: partial, code: [core/Qmtl/Execution/Account.hs, core/Qmtl/Execution/Authority.hs, core/Qmtl/Execution/Dispatch.hs, python/qmtl_runtime/dispatch.py, core/Qmtl/Execution/Joint.hs, core/Qmtl/Portfolio/Quantity.hs, core/Qmtl/Portfolio/Allocation.hs, core/Qmtl/Portfolio/Budget.hs], tests: [contracts/fixtures/dispatch_recovery.json, test/Execution.hs, tests/runtime/test_dispatch.py, scripts/dispatch_trial.py, scripts/host_loss.py, test/Joint.hs, test/Allocation.hs, contracts/fixtures/joint_order.json, scripts/action_cases.py, scripts/action_trial.py, scripts/action_report.py, tests/runtime/test_account_actions.py, contracts/fixtures/account_actions.json, test/Budget.hs, contracts/fixtures/delegation.json]}
  - {concept_id: PLAN-COMPUTE-PLACEMENT, source_doc: placement.md, status: partial, code: [core/Qmtl/Placement/Identity.hs, core/Qmtl/Placement/Buffer.hs, core/Qmtl/Placement/Choice.hs, core/Qmtl/Placement/Pair.hs, core/Qmtl/Strategy/Features.hs, app/Probe.hs, app/Probe/Channel.hs, app/Probe/Execution.hs, core/Qmtl/Placement/Feature.hs], tests: [test/Placement.hs, tests/runtime/test_placement.py, scripts/placement_trial.py, contracts/fixtures/placement.json, scripts/latency_run.py, scripts/latency_report.py, tests/runtime/test_latency.py, tests/runtime/test_latency_accounting.py, contracts/fixtures/strategy_load.json, tests/runtime/test_latency_archive.py, scripts/action_cases.py, scripts/action_trial.py, scripts/action_report.py, tests/runtime/test_account_actions.py, contracts/fixtures/account_actions.json]}
  - {concept_id: CTRL-WORLD-ALLOCATION-TWO-STEP, source_doc: portfolio.md, status: planned}
  - {concept_id: CTRL-REBALANCING-SCHEMA-HANDSHAKE, source_doc: portfolio.md, status: partial, code: [core/Qmtl/Execution/Joint.hs, core/Qmtl/Portfolio/Quantity.hs, core/Qmtl/Portfolio/Allocation.hs, core/Qmtl/Portfolio/Budget.hs], tests: [test/Joint.hs, test/Allocation.hs, contracts/fixtures/joint_order.json, test/Budget.hs, contracts/fixtures/delegation.json]}
  - {concept_id: PORTFOLIO-CONTRIBUTION, source_doc: portfolio.md, status: partial, code: [core/Qmtl/Execution/Joint.hs, core/Qmtl/Portfolio/Quantity.hs, core/Qmtl/Portfolio/Allocation.hs, core/Qmtl/Portfolio/Budget.hs], tests: [test/Joint.hs, test/Allocation.hs, contracts/fixtures/joint_order.json, test/Budget.hs, contracts/fixtures/delegation.json]}
  - {concept_id: SDK-STRATEGY-IR, source_doc: sdk.md, status: partial, code: [app/Protocol.hs, core/Qmtl/Plan.hs, python/qmtl/graph.py, rust/qmtl-sdk/src/graph.rs, app/StrategyWire.hs, python/qmtl/strategy.py, rust/qmtl-sdk/src/strategy.rs], tests: [contracts/fixtures/data_dag.json, tests/runtime/test_services.py, scripts/sdk_conformance.py, contracts/fixtures/strategy.json, scripts/paper_checks.py, tests/runtime/test_strategy.py]}
  - {concept_id: SEM-CAUSAL-STREAM, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Observation.hs, core/Qmtl/Stream.hs], tests: [test/Time.hs, test/compile/haskell/CoreMixed.hs, test/compile/haskell/CoreCoerce.hs]}
  - {concept_id: SEM-DELAYED-STREAM, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Strategy/Input.hs, core/Qmtl/Strategy/State.hs], tests: [tests/runtime/test_strategy.py]}
  - {concept_id: SEM-IMMUTABLE-ARTIFACT, source_doc: semantic_types.md, status: planned}
  - {concept_id: SEM-MUTABLE-EXECUTION-STATE, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Execution/Account.hs, core/Qmtl/Execution/Authority.hs, core/Qmtl/Execution/Dispatch.hs, python/qmtl_runtime/dispatch.py], tests: [contracts/fixtures/dispatch_recovery.json, test/Execution.hs, tests/runtime/test_dispatch.py, scripts/dispatch_trial.py, scripts/host_loss.py]}
  - {concept_id: SEM-DECISION-VALUE, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Strategy/Definition.hs, core/Qmtl/Strategy/State.hs], tests: [contracts/fixtures/strategy.json, tests/runtime/test_strategy.py, tests/runtime/test_decisions.py]}
  - {concept_id: SEM-COMMAND-VALUE, source_doc: semantic_types.md, status: partial, code: [core/Qmtl/Execution/Venue.hs, app/DispatchWire.hs, python/qmtl_runtime/dispatch.py], tests: [contracts/fixtures/latency_path.json, test/Execution.hs, tests/runtime/test_dispatch.py]}
  - {concept_id: TIME-OBSERVATION, source_doc: time.md, status: partial, code: [core/Qmtl/Bar.hs, core/Qmtl/Bar/Eligibility.hs, core/Qmtl/Observation.hs, rust/observations/source.rs, rust/observations/windows.rs, app/Probe.hs, app/Probe/Channel.hs, app/Probe/Execution.hs, core/Qmtl/Placement/Feature.hs], tests: [test/Time.hs, scripts/check_d3.py, scripts/replay_history.py, contracts/fixtures/bar_selection.json, contracts/fixtures/d3_boundaries.json, contracts/fixtures/frozen_quote.json, tests/test_contract_fixtures.py, scripts/market_observations.py, tests/runtime/test_market_channels.py, contracts/fixtures/market_channels.json, scripts/latency_run.py, scripts/latency_report.py, tests/runtime/test_latency.py, tests/runtime/test_latency_accounting.py, contracts/fixtures/strategy_load.json]}
  - {concept_id: CONTRACT-CORE-LOOP-GOLDEN-PATH, source_doc: core_loop.md, status: partial, code: [python/qmtl_runtime/gateway.py, python/qmtl_runtime/world.py, python/qmtl_runtime/recording.py, python/qmtl_runtime/paper.py, python/qmtl_runtime/activation.py], tests: [tests/runtime/test_services.py, contracts/fixtures/recording_service.json, tests/runtime/test_paper.py, scripts/paper_checks.py]}
  - {concept_id: CONTRACT-WORLD-LIFECYCLE, source_doc: core_loop.md, status: partial, code: [python/qmtl_runtime/recording.py, python/qmtl_runtime/paper.py, python/qmtl_runtime/activation.py], tests: [contracts/fixtures/recording_service.json, tests/runtime/test_paper.py, scripts/paper_checks.py]}
  - {concept_id: CTRL-CAMPAIGN-TICK, source_doc: core_loop.md, status: planned}
  - {concept_id: CTRL-LIVE-PROMOTION-GOVERNANCE, source_doc: core_loop.md, status: planned}
```

</details>
