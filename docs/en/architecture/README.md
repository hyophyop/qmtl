---
title: "Architecture"
tags:
  - architecture
  - overview
author: "QMTL Team"
last_modified: 2026-12-13
---

{{ nav_links() }}

# Architecture

## What do you need to know?

| Question | Source |
| --- | --- |
| How do users submit strategies and receive results? | [Core Loop contract](../contracts/core_loop.md) · [World lifecycle](../contracts/world_lifecycle.md) |
| Which services own state and authorize execution? | [Normative architecture](architecture.md) · [Glossary](glossary.md) |
| Where is the code and test evidence? | [Implementation traceability by Concept ID](implementation_traceability.md) |
| What will the next design test? | [Language-neutral framework and venue executor proposal](../design/README.md) |
| How do I deploy and respond to incidents? | [Operations](../operations/README.md) · [Backend quickstart](../operations/backend_quickstart.md#fast-start-validate-and-launch) |
| Which document should I update? | [Documentation policy](documentation_system.md) |

## Design decisions and composition

To apply the [design principles](design_principles.md), find the required capability in the [capability map](capability_map.md), then check permitted inputs in [semantic types](semantic_types.md). [Decision algebra](decision_algebra.md) describes when decisions become order intents or execution commands.

[Runtime composition and workflow guarantees](runtime_composition.md) describes planned bundles and completion and recovery criteria. Check actual support in the traceability table. See [architecture examples](architecture_examples.md) for strategies and data integration.

## Component contracts

### Control plane
- [Core Loop automation](core_loop_world_automation.md) — Campaigns and promotion governance.
- [Gateway](gateway.md): Public ingress, proxy/caching, and stream relay.
- [DAG Manager](dag-manager.md): Graph/node/queue SSOT, diffs, and orchestration.
- [WorldService](worldservice.md): World policy, decisions, activation, and WVG SSOT.
- [World Allocation and Rebalancing Contract](rebalancing_contract.md): dedicated normative contract for the allocation/rebalancing control surface.
- [ControlBus](controlbus.md): Internal control-plane event fabric (Activation/Queue/Policy).
- [World Event Stream Runtime](world_eventstream_runtime.md): Gateway-facing fan-out boundary for activation/queue/policy events.

### Data plane
- [Seamless Data Provider v2](seamless_data_provider_v2.md): Conformance, backfill, SLAs, observability.
- [CCXT × Seamless Integrated](ccxt-seamless-integrated.md): CCXT-backed history/live delivery through Seamless.

### Execution & brokerage
- [Exchange Node Sets](exchange_node_sets.md): Composable execution-layer Node Sets.
- [Execution Layer Nodes](execution_nodes.md): Pre-trade/sizing/execution/fills/risk/timing nodes.
- [Execution State & TIF](execution_state.md): Order state machine and TIF semantics.
- [Lean Brokerage Model](lean_brokerage_model.md): Brokerage integration details.

### Risk
- [Risk Signal Hub](risk_signal_hub.md): Portfolio/risk snapshot SSOT.

## Further reading

### Engineering notes
- [SDK Layering](../maintenance/engineering/sdk_layers.md): SDK dependency layering guide.
- [Seamless Data Provider Modularization](../maintenance/engineering/seamless_data_provider_modularity.md): SDP refactor/module-boundary memo.
- [RPC Adapter Command/Facade Design](../maintenance/engineering/rpc_adapters.md): Adapter complexity reduction patterns.

### Reference appendices
- [Architecture Runtime Reliability](../reference/architecture_runtime_reliability.md): determinism checklist and operational reliability companion.

{{ nav_links() }}
