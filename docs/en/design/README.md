---
title: "QMTL Design Direction and Verification Plan"
tags: [design, runtime, verification]
author: "QMTL Team"
last_modified: 2026-12-13
status: proposed
---

# QMTL Design Direction and Verification Plan

**Proposal under review.** Strategies written in different languages should reproduce decisions from the same inputs. Each venue executor should check current state before sending an order.
See the [architecture map](../architecture/README.md) for current contracts and [implementation traceability](../architecture/implementation_traceability.md) for evidence.

## What should carry forward?

Review the next contracts on `next`. Reproduce Python behavior at the fixed `legacy-python-baseline` tag on `legacy/python`. Treat existing test expectations as evidence of prior behavior. Derive new expectations independently from inputs and invariants.

| Area | Candidate invariant | Open decision |
| --- | --- | --- |
| [Causal inputs](../architecture/semantic_types.md) | Information received after a decision cannot change that historical decision. | How to handle missing receipt times and distinguish recomputed outputs |
| [Order intents and commands](../architecture/decision_algebra.md) | Separate intent generation from authority to send. | Which executor owns final checks and reservations |
| [Graphs and execution context](../architecture/dag-manager.md) | Isolate mutable state across worlds and domains. | Logical graph identity and compatibility with existing NodeIDs |

Start by comparing the temporal alignment observations below with the desired behavior. Language, deployment topology and API compatibility remain open.

## Who decides and who executes?

| Boundary | Responsibility | Information crossing the boundary |
| --- | --- | --- |
| QMTL control plane | Register and version strategies, validate graphs, manage world permissions and activation, evaluate and observe | Approved graph, execution context, authorization version and expiry |
| SDKs and workers | Register operations in languages such as Python and Rust and run them with explicit inputs | Operation ID and version, named ports, schemas, time rules and executable artifact |
| Pure core | Derive readiness, next state, intent or rejection reason from observable inputs and prior state | Inputs and rules used, state transition and proposed action |
| Venue executor | Apply events in order, own the ledger and reservations, recheck before sending, submit and reconcile | Separate records for decision evidence, submission outcome, fill notices and reconciliation |

[WorldService](../architecture/worldservice.md) grants execution authority. Within that grant, the executor checks the latest quote, ledger revision, event sequence, authorization and expiry, then reserves exposure before sending.
If the quote changes or a fill arrives during cancellation after the policy produces an intent, update the ledger first and reject the stale proposal. Keep [decision values and commands](../architecture/decision_algebra.md) distinct through this boundary.

For the first integration candidate, Predict Engine V2, keep quote receipt, policy evaluation and submission inside the existing Rust process.
This avoids a cross-language call on every quote. Haskell is a candidate for verifying pure rules. Language adoption and runtime replacement remain open.

## Which computations can be reused?

Keep the [current NodeID and ComputeKey](../architecture/dag-manager.md) while testing three distinct identities.

- **Logical graph ID** identifies operation semantics and named input bindings. Reordering connection records preserves `9 − 4 = 5`. Swapping the left and right ports yields `4 − 9 = −5`.
- **Executable artifact ID** identifies the selected package or binary and build.
- **Execution and cache keys** include the artifact, world, domain, dataset cutoff (`as_of`), partition and other reuse conditions. Separate caches for different builds of the same graph.

Inspect stored graphs and consumers before deciding how to support existing IDs. Test transport schema compatibility separately from port binding and schema interpretation inside the DAG.

## Start with temporal alignment

Attach a small scenario to [causal inputs](../architecture/semantic_types.md) under `SEM-CAUSAL-STREAM`. Commit `1fd37df7` introduced [Python temporal alignment](../guides/temporal_alignment.md).

### Observations at the Python baseline

Using the late-input case in `tests/qmtl/runtime/sdk/test_temporal_alignment.py`, we fixed one completed bar at event time 1000 and the trigger at 1100, varying only `received_ts`. These results come from `CacheView.align_temporal` with the default policy for each domain.

| Receipt time | live | backtest |
| --- | --- | --- |
| 1100 | Ready | Ready |
| 1105 | Marked late, unavailable | Marked late, ready |
| Field absent | Ready without a late flag | Ready without a late flag |

An absent field leaves actual receipt order unknown. The first design question is whether to withhold the decision or accept other evidence of receipt order. Compare retrospective recomputation separately from decisions available at the time.

### Scenario for the proposed contract

Suppose the quote triggers a decision at 10:00:00 with the same receipt cutoff. A previously received bar that closed at 09:59 is still fresh.

| Receipt order | Expected decision |
| --- | --- |
| The 09:59 bar arrives before the 10:00 quote | Select the 09:59 bar. |
| The 10:00 bar arrives at 10:00:01 | Preserve the prior decision. Consider the new bar only in later decisions. |
| The older bar also exceeds the age limit | Report stale data as the reason for unavailable input. |

The dataset cutoff `as_of` and observed receipt time serve different purposes. Resolve missing receipt times, ties and the exact age threshold before approving the contract.

Limit the first change to one contract, independent expected results, a small event sequence and a record of the first divergence. Include input order, prior state, expected and actual next states, output and rejection reason.

## What evidence informs the next decision?

1. **Specification and verification cost.** Use specification-driven development (SDD) to trace changes. Compare Python property tests with proof-driven development (PDD) using Haskell and LiquidHaskell on the same inputs and time budget. Compare event order against a Quint model. Test an implementation that selects future bars and a specification that omits freshness separately. Include passing controls.
2. **SDK semantics.** Compare readiness, reasons and traces from Python and Rust on identical graphs and events against independent expectations. Include port swaps, build changes and world isolation.
3. **Executor equivalence.** With a limit of 6 and a reservation of 4, requesting cancellation still blocks a replacement of 5. A fill of 1 and its duplicate leave 1 filled and 3 reserved. Only final cancellation confirmation releases the 3 and allows the replacement of 5. Compare ledger and commands after every event. Distinguish [simulation order states](../architecture/execution_state.md) from live reconciliation.
4. **Latency.** After functional equivalence, use identical events and host to measure p50 and p99 across receipt, application, decision and submission, as well as missed opportunities. Record exchange response and fill latency separately.

These are proposed experiments. Implementation equivalence, latency and tool effectiveness remain unverified.

## Related designs

The [labeling contract](labeling_contract.md) covers future information. The [ACK and gap recovery RFC](ack_resync_rfc.md) covers delivery confirmation.
See the [documentation policy](../architecture/documentation_system.md) for adopting proposals and the [Icebox](icebox.md) for inactive reference material.
