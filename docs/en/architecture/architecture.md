---
title: "QMTL Normative Architecture"
tags:
  - architecture
  - design
author: "QMTL Team"
last_modified: 2026-12-13
spec_version: v1.0
---

{{ nav_links() }}

# QMTL Normative Architecture

## Scope

This document defines service boundaries, state ownership and invariants. The [architecture map](README.md) links to component contracts.
[Implementation traceability](implementation_traceability.md) records code and test evidence. [Design direction](../design/README.md) covers proposals under review.

<a id="core-loop-summary"></a>

## Core Loop responsibilities

Authors submit strategies through `Runner.submit(..., world=...)` under the [Core Loop contract](../contracts/core_loop.md).
Gateway coordinates submission and DAG Manager owns the graph. WorldService decides stages and execution authority under the [world lifecycle contract](../contracts/world_lifecycle.md).
The data plane and SDK handle inputs and replay. [Allocation and rebalancing](rebalancing_contract.md) have a dedicated control path.

## 0. Design principles and responsibilities

Authors select the DAG and world. The system handles orchestration and policy enforcement.
Sharing computation across strategies requires matching nodes and compatible execution contexts.
Apply the [design principles](design_principles.md) to compose [capabilities](capability_map.md). Use [semantic types](semantic_types.md) and [decision algebra](decision_algebra.md) to determine which values and commands may connect.

### Responsibility hierarchy and composition boundary

```mermaid
flowchart TB
    F["Product Facade<br/>Runner / CLI / SubmitResult"] --> U["Application Use Cases<br/>submit / evaluate / compute / promote / apply"]
    C["Composition & Operations<br/>process placement / adapter selection"] --> P["Ports & Adapters<br/>storage / bus / executor / HTTP-gRPC"]
    P --> U
    U --> D["Domain Authorities<br/>DAG identity / world policy / ExecutionDomain"]
```

Calls and events may flow back in the other direction, but semantic dependencies
point toward the domain contracts shown above.

| Concern | Semantic/decision owner | Role of composition |
| --- | --- | --- |
| ExecutionDomain | World decisions and domain contract owned by WorldService | Propagate the value and enforce isolation/gates without reinterpreting it |
| World governance | WorldService policy and promotion use cases | Provide approval UI, RPC, event delivery, and operating procedures |
| Durability | The module that owns each state/use case | Implement the required storage/log/recovery ports and select operational guarantees |
| Runtime topology | No semantic owner | Place the same contracts in-process or across distributed processes |
| Personal / institutional | No semantic owner | Example bundles of existing layers, not new Core modes |

Product packaging and process placement are independent. [Runtime composition and workflow guarantees](runtime_composition.md) defines planned bundle selection, lifecycle and guarantees.

The following invariants hold across topologies:

- Preserve NodeID, ComputeKey/EvalKey, and data/code/policy/artifact provenance across boundaries.
- Do not bypass GSG/WVG or ExecutionDomain authority; fail closed on unknown or stale state.
- Isolate world/domain-scoped mutable state and caches, and block external commands in `shadow`.
- State owners MUST define idempotency, completion, and restart/reconciliation outcomes. Adapters declare the guarantees they satisfy, and missing required guarantees MUST make the use case fail closed.

Even in one process, direct calls MUST preserve service contracts. SDKs and test helpers cannot replace WorldService policy or DAG Manager graph authority.

### Default-Safe Principle

- When configuration is thin or ambiguous, **downgrade to compute-only (backtest)**. Missing `execution_domain`/`as_of` MUST never yield live/dryrun promotion.
- WorldService MUST not default to live. Without `allow_live` and policy validation (required signals, hysteresis, dataset_fingerprint), activation/domain switches stay compute-only.
- Even if operators request live, activation stays closed until validation/policy gates pass. Minimal-config or sandbox runs MUST not open real trading; enforce “safe by default → explicit promotion.”

## 1. System Composition: Layer Interactions and Flow

The boxes below are logical ownership boundaries. They do not require separate
processes in every deployment; direct port calls and HTTP/gRPC or event adapters are
different compositions of the same application contracts.

```mermaid
graph LR
  subgraph Client
    SDK[SDK / Runner]
  end
  subgraph Edge
    GW[Gateway]
  end
  subgraph Core
    WS[WorldService (SSOT Worlds)]
    DM[DAG Manager (SSOT Graph)]
    CB[(ControlBus - internal)]
    GDB[(Graph DB)]
    KQ[(Kafka/Redpanda)]
  end

  SDK -- HTTP submit/queues/worlds --> GW
  GW -- proxy --> WS
  GW -- proxy --> DM
  DM --> GDB
  DM --> KQ
  WS -- publish --> CB
  DM -- publish --> CB
  GW -- subscribe --> CB
  GW -- WS (opaque) --> SDK
```

1. **SDK** serializes strategies into DAGs and submits or queries them via the
   Gateway. During execution it consumes ControlBus-driven event streams
   forwarded by the Gateway to react to activation or queue changes.
2. **Gateway** is the public ingress. It proxies WorldService and DAG Manager,
   owns caching, circuit-breaking, and observability, and relays ControlBus
   events to SDKs.
3. **WorldService** is the single source of truth (SSOT) for worlds, policies,
   decisions, and activations. It publishes decision and activation updates to
   the ControlBus.
4. **DAG Manager** is the SSOT for graphs, nodes, and queues. It computes diffs,
   orchestrates queue lifecycle, and publishes `QueueUpdated` events to the
   ControlBus.
5. **SDK** executes only the nodes required by the returned queue mapping and
   gates order publication via OrderGate nodes.

This layering minimises complexity and resource usage by reusing sub-DAGs
rather than entire graphs, enabling global optimisation through targeted
recomputation.

### 1.1 Node Families: Risk, Timing, Execution, Order Publication

The diagram below summarises the current node groups and their execution order.
Risk/Timing gates suppress or delay signals before execution, while the
execution/publish stages record and deliver orders through the brokerage model
and commit log.

```mermaid
flowchart LR
    subgraph Inputs
        D1[StreamInput/Features]
    end
    subgraph Pre-Trade Controls
        R[RiskControlNode\n(portfolio/position limits)]
        T[TimingGateNode\n(session/time rules)]
    end
    subgraph Execution Layer
        X[ExecutionNode\n(order type, TIF, slippage/fees)]
        P[OrderPublishNode\n(commit-log / gateway proxy)]
    end

    D1 --> R --> T --> X --> P
```

Reference material
- Operations guides: [Risk Management](../operations/risk_management.md), [Timing Controls](../operations/timing_controls.md)
- Specifications: [Brokerage API](../reference/api/brokerage.md), [Commit-Log Design](../reference/commit_log.md), [World/Activation API](../reference/api_world.md), [Order & Fill Event Schemas](../reference/api/order_events.md)

### 1.2 Label Nodes/Node Sets Are Training-Only

Label nodes and labeling node sets are **training/evaluation only**. The delayed
label stream contains future information, so it MUST remain isolated from any
order/decision path to avoid leakage.

- Send label streams only to offline storage, training pipelines, or evaluation
  metrics.
- Never connect label outputs to the order path (signal → risk/timing → execution
  → order publish).
- In live mode, `NodeSetOptions.label_order_guard` can warn (`warn`) or block
  (`block`, default) if label outputs are wired into the order path.

Recommended wiring example:

```mermaid
flowchart LR
    subgraph Decision/Order Path
        S[Signal Node]
        R[Risk/Timing Gate]
        O[Order Publish]
        S --> R --> O
    end

    subgraph Labeling (offline only)
        P[Price/Input]
        E[Entry Events]
        L[Label NodeSet (delayed labels)]
        P --> L
        E --> L
        L --> T[Label Store / Training]
    end

    L -. do not connect to orders .-> R
```

### 1.3 Sequence: SDK/Runner <-> Gateway <-> DAG Manager <-> WorldService

The sequence diagram illustrates how a strategy submission flows end-to-end:
SDK/Runner submits the DAG, Gateway mediates DAG Manager and WorldService, and
ControlBus events propagate activation or queue changes back to the SDK in
real time.

```mermaid
sequenceDiagram
    participant SDK as SDK/Runner
    participant GW as Gateway
    participant DM as DAG Manager
    participant WS as WorldService
    participant CB as ControlBus

    SDK->>GW: POST /strategies (DAG submit)
    GW->>DM: Diff + Topic Plan
    DM-->>GW: queue_map + VersionSentinel
    GW-->>SDK: 202 Ack + queue_map
    GW->>WS: Worlds proxy (activation/query)
    WS-->>CB: ActivationUpdated
    DM-->>CB: QueueUpdated
    CB-->>GW: events (activation/queues)
    GW-->>SDK: WS stream relay
    SDK->>SDK: Check decision, activation, risk and timing
    alt Authorized live execution
        SDK-->>GW: OrderPublish (optional)
    else Missing or stale authorization
        SDK->>SDK: Keep order gate closed
    end
```

Implementation details live in the component specifications: [Gateway](gateway.md),
[DAG Manager](dag-manager.md), and [WorldService](worldservice.md). Operational
examples are catalogued under [operations/](../operations/README.md) and
[reference/](../reference/README.md).

### 1.4 Execution Domains & Isolation

- **Domains:** `backtest | dryrun | live | shadow`. Execution domains are owned
  by WorldService. Gating and promotion follow a backend-driven two-phase
  apply (Freeze/Drain -> Switch -> Unfreeze). The SDK/Runner never chooses a
  domain; it simply consumes the outcome of world decisions. The submission
  `meta.execution_domain` is treated only as a **hint**; Gateway normalises it
  against the WorldService decision (e.g., `live` hints are ignored and
  downgraded to compute-only when no fresh WS decision exists).
- [DAG Manager's ComputeKey](dag-manager.md) isolates execution and caches. Services derive and validate keys from world decisions and submission metadata. SDKs MUST NOT inject keys. The target for cross-context cache hits is zero.
- **WVG extensions:** `WorldNodeRef = (world_id, node_id, execution_domain)` keeps
  per-domain state and validation isolated. WorldService exposes `EdgeOverride`
  controls (`backtest -> live` edges are disabled by default) via
  [`EdgeOverrideRepository`]({{ code_url('qmtl/services/worldservice/storage/edge_overrides.py#L13') }})
  and the API route [`/worlds/{world_id}/edges/overrides`]({{ code_url('qmtl/services/worldservice/routers/worlds.py#L109') }}).
- **Envelope mapping:** Gateway/SDKs annotate ControlBus/WebSocket copies of
  `DecisionEnvelope` objects with an `execution_domain` field derived from
  `effective_mode`. The canonical WS schema omits this field. The mapping is
  `validate -> backtest (orders gated OFF)`, `compute-only -> backtest`,
  `paper/sim -> dryrun`, `live -> live`, while `shadow` remains operator-only.
  Runner/SDK preserves `shadow` as a distinct execution domain, but order
  publish paths remain hard-blocked in `shadow`. Ambiguous aliases like
  `offline`/`sandbox` downgrade to backtest.
- **Queue namespaces:** Production deployments SHALL partition topics with the
  prefix `{world_id}.{execution_domain}.<topic>` and enforce cross-domain access
  via ACLs. Operational namespace defaults to `live`. If a world decision is
  missing or stale, the effective execution mode falls back to `compute-only`
  (backtest, orders gated OFF).
- **WorldNodeRef independence:** Distinct execution domains MUST NOT share
  state, queues, or validation artifacts. When reuse is required, leverage the
  immutable Feature Artifact plane (Sec.1.5).
- **Promotion guard:** WVG `EdgeOverride` entries disable `backtest -> live`
  paths until a two-phase apply completes and policy explicitly re-enables them.

### 1.5 Feature Artifact Plane (Dual-Plane)

- **Goal:** Isolate immutable feature artifacts from strategy/execution runtime
  state while enabling safe reuse across domains.
- **Key:** Artifacts SHALL use `(factor, interval, params, instrument, t, dataset_fingerprint)`.
  Reject hydration and lookup if the fingerprint does not match the requested snapshot.
- **Storage:** Any immutable backend (object storage, filesystem, RocksDB) is
  acceptable as long as live services mount it read-only.
- **Sharing policy:** Only feature artifacts may be shared across domains and
  they MUST remain read-only. Runtime caches (ComputeKey scoped) are never
  shared.
- **Retention & backfill:** Owners SHOULD version artifacts, document retention policy,
  and define explicit backfill workflows. Removing artifacts requires assessing
  downstream consumers.
- **ComputeKey interplay:** When runtime cache hits occur, the ComputeKey scope
  enforces domain isolation; feature artifacts are treated strictly as inputs.
- **Implementation note:** The currently shipped store/adaptor set is tracked in
  [QMTL Implementation Traceability](implementation_traceability.md). The
  normative contract here is only that backtest/dryrun may write artifacts,
  while live/shadow consume them read-only.
- **CLI/backfill guidance:** Pin `cache.feature_artifact_dir` for local replays
  and limit `cache.feature_artifact_write_domains` to keep replay and promotion
  pipelines isolated.

### 1.6 Clock & Input Guards

- Backtest/dryrun domains use `VirtualClock` with a mandatory `as_of` timestamp.
  Live runs use `WallClock`. Mixed usage MUST fail during build or static
  validation.
- All backtest input nodes SHALL provide `as_of` (dataset commit). Gateway
  either rejects requests that omit it or downgrades them to a safe mode.
- SDK annotations can declare the intended clock, but WorldService/Gateway
  make the final decision. Conflicts revert to `compute-only` (backtest, orders
  gated OFF).

### 1.7 Global and world-local graphs

- DAG Manager owns the append-only, content-addressed Global Strategy Graph (GSG). Identical content MUST have one NodeID.
- WorldService owns the World View Graph (WVG). It references the GSG and manages validation results, activation, policies and `EdgeOverride` per world. Gateway relays and caches this state.
- Validation and suspension decisions MUST remain world-local unless propagation scope, rules and TTL are explicit.

## 2. Strategy State Transition Scenarios

| Scenario Type | Primary Cause                     | Secondary System Response                 | Outcome / Interpretation                                       |
|---------------|-----------------------------------|-------------------------------------------|-----------------------------------------------------------------|
| Optimistic    | Reusable compute hash              | DAG diff skips redundant nodes            | Resource savings and shorter strategy turnaround time           |
| Neutral       | Concurrent topic creation request  | Kafka idempotent API resolves duplicates  | Queue creation remains consistent without manual coordination   |
| Pessimistic   | Gateway Redis state loss           | Recovery via AOF + PostgreSQL WAL         | Durable recovery path prevents unrecoverable ingestion states   |

---

## 3. Graph identity and input processing

The SDK and Gateway normalize specifications with `CanonicalNodeSpec`. Gateway MUST reject a submitted NodeID that differs from its recomputed value.
[DAG Manager §1.3–1.4](dag-manager.md) defines hash inputs, schema compatibility, TagQuery normalization and execution keys.
Discovering queues via [TagQuery](../reference/tagquery.md) MUST preserve node identity.

Version Sentinel distinguishes deployment versions independently of strategy code. Operators adjust traffic through [canary rollout](../operations/canary_rollout.md). [ControlBus](controlbus.md) delivers changes.

### 3.1 Multi-input windows in the Python SDK

- The SDK keeps the latest `period` samples per upstream and `interval`. Each value has an upstream, interval, window position and field. Bucket timestamps using `timestamp - (timestamp % interval)`.
- Flag gaps in regular inputs and apply the input's resynchronization or missing-data policy. All required windows MUST be full before computation.
- `Node.feed` updates the cache and readiness. Runner invokes the pure `compute_fn` on a read-only [CacheView](../guides/cacheview_helpers.md). Queue publication and storage happen outside the computation.

Window length alone cannot establish what was observable at decision time. Distinguish the dataset `as_of` from receipt of individual events. The [temporal alignment proposal](../design/README.md) explores consistent readiness across languages.

### 3.2 Runtime reliability and determinism

Operational reliability proposals, determinism checklists, and observability/runbook links are maintained in [Architecture Runtime Reliability](../reference/architecture_runtime_reliability.md). This architecture page stays focused on service boundaries and invariants.

---

## 4. Eval Keys, World Bindings, and Propagation

### 4.1 Evaluation context

[WorldService's EvalKey](worldservice.md) scopes validation reuse. Even with an identical NodeID, a change in world, domain, contract, dataset, code or resource policy requires reevaluation.

### 4.2 World ID Propagation

`world_id` flows from the Runner into `TagQueryManager` and `ActivationManager`
so queue lookups and activation subscriptions remain world-aware. Nodes and
metrics include the identifier for auditability.

```mermaid
sequenceDiagram
    participant R as Runner
    participant T as TagQueryManager
    participant A as ActivationManager
    participant N as Nodes / Metrics
    R->>T: world_id
    R->>A: world_id
    T->>N: queue lookup with world_id
    A->>N: activation(world_id)
```

```python
from qmtl.runtime.sdk import Strategy, StreamInput, Runner

class FlowExample(Strategy):
    def setup(self):
        price = StreamInput(tags=["BTC", "price"], interval="1m", period=30)
        self.add_nodes([price])

Runner.submit(FlowExample, world="arch_world")
```

`TagQueryManager` includes `world_id` in `GET /queues/by_tag` requests,
`ActivationManager` polls `/worlds/{world_id}/activation`, and OrderGate metrics
emit world-scoped labels.

### 4.3 WorldStrategyBinding (WSB)

- **Definition:** `WSB = (world_id, strategy_id)` binding. Created idempotently
  per world during submission.
- **Submission:** `POST /strategies` accepts `world_ids[]` (preferred) or
  legacy `world_id`. The SDK still recommends running a dedicated process per
  world when operating multi-world strategies.
- **Behaviour:** Gateway upserts the WSB via WorldService after each diff so the
  WVG contains a `WorldNodeRef(root)` anchor. Activation and decision records
  are always stored world-locally.

Runner consumes WorldService's `DecisionEnvelope` and `ActivationEnvelope` and MUST block orders until both are valid. [Core Loop automation](core_loop_world_automation.md) covers promotion criteria and two-phase apply.

---

### 4.4 Examples and data on-ramp

Strategy examples, Seamless data on-ramp notes, TagQuery examples, and cross-market examples now live in [QMTL Architecture Examples](architecture_examples.md). The world-owned data wiring contract is defined separately in [World Data Preset Contract](../world/world_data_preset.md).

---

## 5. Component Responsibilities & Technology Stack

| Component | Primary responsibility | Representative adapters/technology |
| --- | --- | --- |
| SDK / Runner | User facade, DAG serialization, and local node execution; no policy or global SSOT | Python 3.11, Ray, Pydantic |
| Gateway | Public submission boundary, submission workflow/FSM, service-call coordination, and event relay | FastAPI, Redis, PostgreSQL, xstate-py |
| DAG Manager | GSG and Queue-metadata authority, DAG diff, and queue-lifecycle coordination | Neo4j 5.x, APOC, Kafka Admin Client |
| WorldService | WVG, world policy/decision/activation, and promotion-lifecycle authority | FastAPI, Redis, PostgreSQL |
| Infra / Adapters | Messaging, storage, execution, and observability mechanisms implementing owner-module ports | Redpanda, Prometheus, Grafana, MinIO |

### 5.1 State ownership and recovery

Durability is not a single grade for the whole stack. Each state-owning module MUST
define its authoritative store, which transitions and artifacts MUST be durable before
acknowledgement, idempotency keys, projection/cache rebuild, and the outcomes preserved
after restart and reconciliation. Adapters and operations composition select media,
WAL/AOF, replication, and brokers. If an adapter provides weaker guarantees, it MUST
declare them and block use cases that require the missing guarantees.

[Runtime composition and workflow guarantees](runtime_composition.md) defines the evidence each state owner MUST provide for completion. For example, WorldService apply completion alone cannot establish execution gate convergence. See the [ACK and gap recovery RFC](../design/ack_resync_rfc.md) for open questions.

## 6. Commit-Log Boundary

QMTL records material state transitions that cross service boundaries in an
append-only commit log. This does not make the log the SSOT for every module state.
Each state owner defines the relationship among its authoritative store, log, and
projections, plus its replay or reconciliation recovery procedure.

1. Each ComputeNode emits to a dedicated Kafka topic, allowing historical replay.
2. DAG Manager records queue creation/updates and publishes `QueueUpdated` and
   `sentinel_weight` events to the ControlBus topic.
3. Gateway appends strategy submissions to `gateway.commitlog_topic` (default:
   `gateway.ingest`) before diffing, and provides at-least-once processing by
   committing Kafka consumer-group offsets only after successful handling.
4. WorldService emits activation/decision events on the ControlBus, and Gateway
   subscribes and relays those updates to SDK/clients.

The commit-log boundary reinforces ownership and provides a basis for the recovery
semantics declared by each module. Selecting a particular broker or store does not,
by itself, establish a recovery or availability guarantee.

---

## 7. Supplemental references

- [Architecture Runtime Reliability](../reference/architecture_runtime_reliability.md): determinism checklist, runtime reliability proposals, observability links
- [QMTL Architecture Examples](architecture_examples.md): strategy examples and data on-ramp examples
- [World Event Stream Runtime](world_eventstream_runtime.md): activation/queue/policy fan-out boundary
- [ACK/Gap Resync RFC (Draft)](../design/ack_resync_rfc.md): ACK/gap resync design discussion

{{ nav_links() }}
