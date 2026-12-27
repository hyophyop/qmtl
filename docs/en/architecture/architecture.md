---
spec_version: v2.0
---

# Capabilities and state owners

Three decisions shape the [strategy lifecycle](../contracts/core_loop.md). The **execution planner** locates computations, the **world** sets operating scope and capital, and the **executor** decides what may happen now. Keep inputs and state ownership separate even within one process.

[Physical receive and send paths](network.md) belong to the execution plan. Changing paths preserves ownership of logical subscriptions and commands.

## From logical graph to execution

Strategies declare dependencies within a decision as a directed acyclic graph (DAG). Solid arrows show values exchanged from submission to recording. Dotted arrows carry evidence into the next evaluation. Fills become inputs to later decisions.

```mermaid
flowchart TB
    SDK["Python · Rust SDK"] -->|DAG and world| G["Gateway"]
    G -->|Graph and queries| D["DAG Manager"]
    G -->|Version and approval request| W["WorldService"]
    D -->|Plan version and tested scope| W
    D -->|Inputs and execution plan| R["Runtime"]
    W -->|Policies and grants| R
    W -->|Limits| L["Account ledger"]
    R -->|Applied positions and outcomes| E["Execution records and reconciliation"]
    L -->|Obligations and attribution| E
    E -.->|Placement costs| D
    E -.->|Results and obligations| W
```

1. The [SDK](sdk.md) submits named connections and required capabilities. The Haskell core validates declarations at the boundary and converts them to [semantic types](semantic_types.md). Execution feasibility requires an observation order for each input.
2. The planner finds [common computations](computation.md) across strategy graphs. It generates [placement candidates](placement.md) for eligible segments and selects using measured evidence. Plans describe both in-process calls and transfers across hosts.
3. A data-only DAG performs only the reads, publications and storage the world allows. For trading strategies, the world reviews the plan, replay and simulation to approve [allocation](portfolio.md) and operating scope. Executors apply input and grant versions and reconcile the ledger. Block new exposure until ready.
4. After the [observation boundary](time.md) applies inputs, the strategy computes an [intent](decision_algebra.md) and the order planner computes proposals. The [executor and account ledger](execution.md) check send conditions and limits for each command. Responses and fills become new inputs.
5. Decision records link input positions, strategy, build, plan and policy versions, outcomes and causes. The world reviews realized results and outstanding obligations. The planner uses measurements in the next placement comparison.

## Two execution modes with one service path

Concept ID: `CAP-RUNTIME-MODES`

Both modes use the same service implementations, submission API, messages, failure semantics and recovery rules. Gateway connects request IDs to progress queries. DAG Manager manages graphs, published outputs, versioned [TagQuery](computation.md) resolutions and placement plans. WorldService owns world evaluation and grants. Gateway cannot assume either authority or declare completion from acceptance alone. The services use pure functions from the Haskell core. LiquidHaskell checks run at build time.

| Mode | Services and storage | Failure and shutdown |
| --- | --- | --- |
| `pseudo-distributed` | The project automatically prepares real service processes, event delivery and QuestDB for the [first run](../contracts/first_run.md) on one host. | Identify the failing service and cause. Clean up only owned processes and preserve storage required for resumption. |
| `distributed` | The same clients connect to deployed services, event paths and storage. | Hold affected actions when connectivity, authentication or capabilities are missing. Closing a session must leave external services running. |

Mode selection is independent of world, execution domain and live grants. Report connectivity, supported actions and durability and recovery scope per service. Never silently downgrade the mode or storage guarantees. Single-host success cannot qualify multi-host recovery. Local versus shared placement of pure computation is a separate decision within either mode.

### Sessions and service lifetimes

Each SDK or CLI session owns its connection settings, authentication scope, access to subscriptions and caches, and background work. Supported synchronous and asynchronous calls and the CLI follow the same [request and retry rules](../contracts/core_loop.md). Closing a session must leave the caller's event loop and other sessions' resources intact.

Complete cleanup of any owner already started even on repeated cancellation or dropping the asynchronous session. Processing events for other sessions must not wait for that shutdown. Publish only a complete, verified executable at its final name on dedicated storage. Allow retries after interrupted copies and stop startup on mismatched final contents.

Connect unattended to explicit targets. Report process liveness separately from dependency readiness for each action. If local startup fails or the user cancels, release only temporary resources acquired by that attempt in reverse dependency order. Preserve resumable data. When concurrent starts cannot be isolated, identify the conflicting resource, failing stage and recovery steps without revealing secrets.

Measure [startup](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/startup.json) with a monotonic clock after spawning each service. This configuration allows 45 seconds for QuestDB and 15 seconds for each other service. A local SDK waits up to 120 seconds for the owner's first response. Check before waiting and after receiving a complete reply. Apply cancellation first, then `startup_exited` if the service child has ended and `startup_timeout` if no time remains. Advance only with readiness evidence before the deadline. Cleanup time is separate.

Report `address_in_use` for a port already in use and `startup_failed` for a process that cannot start. The stage names the affected service or the `launcher` waiting for the owner. Give the cause and next action. Never automatically redirect a failed attempt to another address or store. Reopen the same path using existing receipts.

A [complete request or response](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/response_completion.json) requires the entire advertised body. If the sender stops short, the QMTL service rejects the request as `http / invalid_input` before handling it, even with valid JSON. A partial response followed by disconnect cannot establish success or refusal. The SDK reports `transport / connection_failed` on reads and `gateway / outcome_unknown` for an uncertain submission or resume. Never resend automatically. [Look up the original request ID](../contracts/core_loop.md) to check acceptance and current progress.

Gateway and DAG Manager may each keep one loopback connection for admission. WorldService holds at most two idle connections and must still serve new operator requests. Check project, credentials, build and [current read access](../contracts/core_loop.md) on every request, including on a reused connection. Discard the connection after an incomplete response or owner shutdown.

For a read of a [previously confirmed research result](../contracts/forecast.md), the Gateway may reuse one loopback connection to the DAG Manager. The DAG Manager holds at most one idle connection for this purpose and continues to serve other requests and operator actions. Check current access for the principal and verify the lineage on every call. Return only a confirmed result. Do not request new computations or writes on this connection. Both owners discard the connection after an incomplete response and never resend automatically. External TLS calls open a separate connection per request.

A [kernel exchange](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/kernel_exchange.json) must take less than five seconds on a monotonic clock from just before the owner writes the request through receipt of the final newline. Partial progress never extends the deadline. Startup, waiting for a turn and cleanup are separate. This bound does not qualify a strategy deadline.

A complete domain refusal answers its own request and allows another call. Report `kernel / kernel_unavailable` on interrupted I/O, deadline expiry or a malformed reply and discard the pipe. Never deliver a late reply to a different caller or retransmit automatically. Retain `message_limit` for a complete oversized response and discard the pipe. Reopen the owner and reconcile against [confirmed records](../contracts/core_loop.md).

Storage and delivery paths identify owners, versions, retention scope and recovery positions. Write acceptance, durable storage, contiguous reads, delivery and application each require their own evidence. [Recovery trials](../verification/replay.md) distinguish a production configuration on one host from handoff across hosts.

## How an event reaches the next decision

This path applies to a trading strategy. A data-only DAG finishes by publishing or storing a permitted result after observation and computation.

```mermaid
sequenceDiagram
    participant A as Adapter
    participant E as Venue executor
    participant L as Account ledger
    participant S as Strategy instance
    participant P as Order planner
    A->>E: Fill ID and sequence
    E->>L: Validated fill and original order
    E->>S: Remaining size and applied position
    L->>S: Attributed inventory and applied position
    alt Both applied the same fill
        S->>S: Freeze inputs and transition
        S->>P: Intent and snapshot
        P->>E: Keep, reconcile or propose
        opt New exposure candidate
            E->>L: Reserve
            L-->>E: Result and revision
            opt Reservation committed
                E->>E: Prepare records and recheck current conditions
                opt Single-use authorization consumed and recovery assured
                    E->>A: Authorized command
                    A-->>E: Later external notices
                end
            end
        end
    else Awaiting confirmation
        S-->>E: Hold with reconciliation reason
    end
```

An arrow need not cross a process or network boundary. Requests and receipts connect order and ledger transitions. The [strategy instance](sdk.md) owns private state, timers and application order across markets. Pure strategy and order planning functions take verified read-only values. The runtime boundary handles persistence, clocks and networking.

## Capability boundaries

| Capability | Input and result | Authority and constraints |
| --- | --- | --- |
| Observation · Concept ID: `CAP-OBSERVATION` | Source notification → ordered, versioned event | Record receipt and application and expose gaps. |
| Features · Concept ID: `CAP-FEATURE-EXTRACTION` | Permitted observations and history → derived value | No direct source fetches. |
| Labels · Concept ID: `CAP-LABELING` | Later history → evaluation value for a target time | Cannot feed back into that past decision. |
| Inference · Concept ID: `CAP-INFERENCE` | Available model and features → prediction | Retain model completion time and training scope. |
| Decision · Concept ID: `CAP-DECISION` | Observations and read-only state → strategy target or intent | Cannot issue external commands. |
| Order planning · Concept ID: `CAP-EXECUTION-PLANNING` | Intent and order state → keep, reconcile or propose changes | Separate from computation placement. |
| Execution state · Concept ID: `CAP-EXECUTION-STATE` | Order and fill events → remaining quantities and obligations | Only the respective market order owner and account reservation owner may update each. |
| Execution adapters · Concept ID: `CAP-EXECUTION-ADAPTERS` | Authorized command → dispatch record and external notifications | Declare capabilities and preserve uncertain outcomes. |
| Risk policy · Concept ID: `CAP-RISK-POLICY` | World policy and exposure → action limits and expiry | The executor may still reject within the applied scope. |

## How a change affects modules

Review dependencies by identifying what must change together. Adapters turn external formats into domain events. The execution loop passes events and transition results between owners. Order and ledger owners do not depend on each other's internal storage formats.

- Supporting fee corrections changes adapter validation, [ledger entries and performance reconciliation](portfolio.md). Preserve spread calculations and strategy declarations in both SDKs that do not consume fees.
- Changing the tie order for [multi-market strategy M](sdk.md) requires versioning and retesting input ordering, recovery records and strategy expectations. Keep fee accounting unchanged.

## Implementation and verification boundaries

Following the [language decision for the first implementation](../design/README.md#why-haskell-and-liquidhaskell), write transitions in Haskell and check critical invariants with LiquidHaskell. Pure executor transitions take validated events, explicit time, policy and prior state and return the next state and actions or rejection reasons. The caller performs effects, checks version conflicts and records results. Link assumptions and coverage to [specifications and proofs](../verification/assurance.md).

Per-event synchronization with a remote queue or policy service is optional. Serialize only where required for input ordering, conflicting account resources and transfers of publication or dispatch authority. Limits that the executor cannot establish independently require an authoritative reservation before use. Check both modes for equivalence and measure path costs in [replay trials](../verification/replay.md).
