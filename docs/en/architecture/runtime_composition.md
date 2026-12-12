---
title: "Runtime Composition and Workflow Guarantees"
tags:
  - architecture
  - runtime
  - composition
  - reliability
author: "QMTL Team"
last_modified: 2026-08-10
status: planned
---

{{ nav_links() }}

# Runtime Composition and Workflow Guarantees

## Status and purpose

This document defines how QMTL preserves one user submission flow while
composing the same semantic contract from lightweight personal local execution
through institutional multi-service placement.

"local-lite", "single-host-full", and "distributed" are planned delivery-bundle
identifiers. None currently means an officially implemented, packaged, or
operationally qualified offering. Consult
[implementation traceability](implementation_traceability.md) and the relevant
operations and qualification documents for implementation status and evidence.

The document fixes two contracts together.

- A bundle composes service placement, adapters, and operating defaults; it does
  not redefine policy or domain completion semantics.
- An effectful workflow distinguishes accepted, committed, propagated, and
  execution-safe/reconciled; retry and recovery preserve that distinction.

Related documents:

- [Architecture overview](architecture.md)
- [QMTL design principles](design_principles.md)
- [Core Loop contract](../contracts/core_loop.md)
- [World lifecycle contract](../contracts/world_lifecycle.md)
- [ControlBus](controlbus.md)
- [ACK/Gap Resync RFC (draft)](../design/ack_resync_rfc.md)

## Hierarchy and non-goals

QMTL does not add another global mode axis. Semantic authority is defined before
outer composition.

| Layer | What it owns |
| --- | --- |
| User facade | One submission and read-result surface. Runner now, planned QMTLRuntime/RunnerSession later |
| Application workflow | Inputs, errors, and completion conditions for submit, diff, evaluate, and apply |
| Domain authority | Gateway submission workflow, DAG Manager GSG, WorldService WVG/policy |
| Composition bundle | Service placement, adapter selection, resource lifecycle, readiness |
| Infrastructure | Storage, event transport, process supervisor |

- DeploymentProfile(dev | prod) is a dependency-validation and fail-fast
  posture. It is not a bundle selector or ExecutionDomain value.
- ExecutionDomain and World policy remain owned by WorldService. A bundle or
  facade does not select the value or promote it to a stronger domain.
- Runtime topology places logical services. A bundle is a composition that
  chooses topology, adapters, and operating defaults for a specific use case.
- Durability is not a stack boolean or bundle name. It is the SSOT, log,
  projection, and restart contract of each state owner and use case.

Here, a runtime delivery bundle names the runtime-composition part of a
product/operations bundle; it is not another peer axis. For example, a personal
or institutional product bundle may select one delivery bundle for each runtime
instance.

The first bundles on this roadmap are service-boundary compositions. They
compose real Gateway, WorldService, and DAG Manager processes across the
existing HTTP/gRPC/event boundaries. An embedded topology using direct
in-process ports remains a permitted future design choice, but is neither the
first bundle implementation nor a weaker fallback.

The following are non-goals.

- Adding profile: local or a local ExecutionDomain
- Allowing Runner/SDK to replace the WorldService or DAG Manager SSOT
- Automatically falling back to a weaker bundle or dev fallback when a bundle
  cannot start
- Declaring one storage product a sufficient condition for a durable bundle

## Composition bundle model

### Selection and user surface

Users should not learn a different submission API per bundle. The current
product entry point is Runner.submit(..., world=...); a later
QMTLRuntime/RunnerSession facade is a planned instance-scoped lifecycle surface
for that one flow.

The intended shape is below. It is not a currently public API; #2111 owns its
implementation contract.

    async with QMTLRuntime.open(bundle="local-lite", config=...) as runtime:
        result = await runtime.submit(strategy, world="research")

If a synchronous surface is added, it must be a separate wrapper that owns the
whole runtime lifetime and event loop. It must not implicitly bridge a runtime
created on an unrelated active loop into a separate Runner.submit thread/loop.

Bundle selection must be explicit and verifiable. If the requested bundle or
capability is unavailable, initialization or configuration validation must
fail; it must not silently degrade to local-lite or a dev fallback.

### Service boundaries and the common flow

All three bundles preserve the same logical flow.

| Call or event | Responsibility |
| --- | --- |
| Runner or planned QMTLRuntime → Gateway | External submit boundary and workflow coordination |
| Gateway → WorldService | World policy, evaluation, activation |
| Gateway → DAG Manager | DAG diff, queue binding |
| WorldService/DAG Manager → ControlBus → Gateway | Versioned control events and relay/reconciliation |

Gateway coordinates the submission workflow. It does not absorb the authority
of WorldService or DAG Manager and does not infer their state from HTTP/gRPC
success alone. Events are not request/response by-products: they have
independent ordering, duplication, and reconciliation contracts.

### Capability manifest

Each bundle must have a versioned capability manifest in code or configuration
that declares:

- bundle ID and revision, included logical services, and actual endpoints and
  protocols;
- selected adapters and the guarantee each provides for the relevant state
  owner;
- supported workflow stages and read, write, and external-effect eligibility;
- resources it creates and owns versus resources it borrows;
- allowed DeploymentProfiles, startup order, readiness criteria, and
  shutdown/recovery procedure;
- explicitly unsupported actions and the fail-closed reason.

The manifest does not use a global flag such as durable=true. Strategy
submission retry, DAG queue-metadata restoration, World activation
reconstruction, and ControlBus replay are separate capabilities.

### Current executable contract boundary

The first code contract is not a bundle-running root. It is the selection and validation
boundary that a later root will consume.

- `qmtl.foundation.runtime_bundle` represents bundle IDs, service bindings, state-owner
  adapter guarantees, owned/borrowed resources, action eligibility, and explicit unsupported
  reasons in immutable manifests. Selection looks up only the exact ID and fails on a missing
  capability, action, or profile; containment checking is for conformance only and never
  authorizes a substitution.
- The optional `composition` section of unified configuration accepts `bundle`,
  `required_capabilities`, and `requested_actions`. `profile` remains a top-level setting, and
  ExecutionDomain is not a composition field. `qmtl config validate --target composition`
  validates an explicit selection.
- The executable-manifest registry is intentionally empty today. The documented three bundle
  names are not pre-registered, so requesting any bundle cannot look runnable or fall back to
  a weaker configuration.

The regression authority for the workflow contract is the test-local fixture in
`tests/e2e/core_loop/test_workflow_conformance_contract.py`. It does not merge service state
machines; it fixes the observable meaning of raw HTTP/gRPC success being capped at accepted,
same-key/fingerprint retries, timeout as unknown, owner-record restart, and reordered events
with snapshot reconciliation. Evidence that an actual service adapter conforms to that fixture,
and registering a bundle manifest, are later work.

### Planned bundles and capability containment

| Bundle | User intent and placement | Minimum composition boundary | Explicit non-claims |
| --- | --- | --- | --- |
| local-lite | Fast strategy authoring and validation on one host | Real Gateway, WorldService, and DAG Manager services with lightweight local adapters | Live promotion, capital apply, external orders, and durable/restart guarantees unless a manifest separately proves them |
| single-host-full | Verify and operate production-shaped services together on one host | The three services, required persistence/event adapters, readiness, and recovery boundaries | Multi-host HA, rolling upgrades, regional-failure tolerance |
| distributed | Institutional operation with services on remote or multiple hosts | The same application contract, remote endpoints/service discovery, and production-adapter contracts | HA, promotion, or external-effect eligibility merely from the name |

The intended containment of user workflow capabilities is
local-lite ⊆ single-host-full ⊆ distributed-qualified. distributed-qualified is
not a fourth bundle. It describes a particular distributed manifest that has
passed its required qualification. The relation does not mean identical service
semantics or storage technology; it means a higher bundle preserves the allowed
user flows and their result meaning from a lower bundle.

local-lite must make WorldService-authorized backtest/dryrun flows simple. It is
not a basis for overriding WorldService's ExecutionDomain decision or
automatically permitting a stronger action. single-host-full can add event,
persistence, and restart evidence, but it does not by itself mean HA.

single-host-full is where production-shaped adapters are composed on one host.
For example, a configuration using QuestDB or Redis can belong to this bundle
when it declares the required capability and recovery evidence for each state
owner. The presence of those products alone does not establish end-to-end
Core Loop completion or recovery guarantees.

## Ownership, lifecycle, and isolation

As a composition root, a bundle owns only the processes, clients, storage
handles, and background tasks it creates. A resource injected from outside is
borrowed: bundle shutdown does not close it and releases only its declared
lease.

A lifecycle implementation must satisfy the following.

1. Start proceeds to the next stage only after dependency ordering and
   readiness are satisfied.
2. A partial-start failure or cancellation reverses the already-started owned
   resources.
3. Repeated start/stop and double-close are safe, and shutdown leaves no task
   or listener behind.
4. Separate bundle instances do not share graph paths, topic namespaces, caches,
   runner services, or event checkpoints.

This contract specifies resource ownership before merely claiming an idempotent
lifecycle. Opening two runtimes in one process cannot be claimed without these
isolation and ownership checks.

## Workflow completion, idempotency, and recovery

### Workflow ownership

Workflow completion is defined by the module that owns the effect and SSOT, not
by the bundle.

| Workflow | Authoritative state and result owner | Recovery/reconciliation responsibility |
| --- | --- | --- |
| Strategy submission | Gateway submission workflow; it does not own graph or World SSOT | Gateway queries and converges DAG Manager and WorldService outcomes using the same operation identity |
| DAG diff and queue binding | DAG Manager GSG and Queue metadata | DAG Manager reconstructs diff/queue operations and event-publication state |
| World evaluation, apply, and activation | WorldService WVG, policy, and activation state | WorldService provides authoritative snapshot/run state; required consumers reconcile from it |
| Applying a control-event relay | Gateway relay checkpoint and client-facing projection | Gateway corrects relay state with sequence and snapshot/state hash; the source-event SSOT stays with the publishing service |

The implementation boundary should be workflow-specific application contracts,
not a service-wide client or a fat port. Command, event subscription, and
authoritative snapshot/reconcile use separate ports, and transports map
HTTP/gRPC status to application errors only at the edge. An effectful command
context must retain at least principal or authorization scope, correlation ID,
and idempotency key.

### Observable completion stages

These stages do not force one new enum on every module. Each effectful workflow
must map its own state and evidence to the meanings below.

| Stage | Required meaning and evidence | It does not yet mean |
| --- | --- | --- |
| accepted | The request passed authentication, normalization, and authorization and received a workflow identity | An authoritative state change, discoverability after restart, or downstream application |
| committed | The state owner atomically recorded authoritative state and a record that identifies and retries the same request | Event-consumer application or execution-gate convergence |
| propagated | The workflow's declared required consumers applied the versioned change or left a verifiable delivery checkpoint | Receipt by every optional SDK/WebSocket consumer or permission for an external effect |
| execution-safe/reconciled | Required gates, authoritative snapshots, and ordering/duplicate corrections converged to a state safe for the next controlled action | Live-promotion approval or proof that an order actually occurred |

rejected and failed are explicit terminal results. After a timeout, connection
loss, or process crash, the result is not inferred as failed; it is unknown.
unknown is an observation requiring query and reconciliation using the same
workflow identity, not permission to start a new effect.

Current WorldService apply completion and a Gateway single Activation ACK are
different evidence. An ACK can be propagated evidence that Gateway applied an
activation event in order, but it is not completion for every SDK/WebSocket
consumer or external execution. Do not claim execution-safe/reconciled before
snapshot/state-hash reconciliation and required gate checks.

### HTTP, gRPC, and event acknowledgement

A raw HTTP 2xx or gRPC OK is a transport acknowledgement, not an automatic
workflow completion stage. An effectful-command response must, when
implemented, make explicit:

- workflow_id, current stage, authorization scope, and correlation ID;
- the idempotency key and identity of the normalized request fingerprint;
- stage evidence or a status/reconciliation surface that exposes it.

Without stage and evidence in the response, a successful response is
interpreted as at most accepted. 409 means a different fingerprint reused the
same scope/key and must not create a new effect. A timeout, connection failure,
or 5xx is unknown.

A ControlBus ActivationAck confirms Gateway receipt and ordered application. It
does not confirm downstream WebSocket receipt or reopening an order path. After
a detected sequence gap, ACK and relay are withheld until normal contiguous
processing or the RFC's liveness procedure. Forced reordering alone is not
semantic convergence; claiming execution-safe/reconciled still requires
authoritative-snapshot reconciliation. Concrete gap-timeout and freeze policy remain governed by the
[ACK/Gap Resync RFC](../design/ack_resync_rfc.md).

### Idempotency, partial failure, and restart rules

- Every effectful command has a stable idempotency key within its authorization
  scope. A facade may create it, but every retry reuses the same key.
- A state owner records workflow kind, authorization scope, idempotency key, and
  a canonical request fingerprint. A duplicate with the same fingerprint returns
  or reconciles the same workflow and latest evidence; a different fingerprint
  is rejected as a conflict.
- If Gateway loses a response after calling DAG Manager or WorldService, it does
  not guess and start a new diff, queue, or apply. It queries the downstream
  owner with the same operation identity and resumes from the stored stage when
  necessary.
- To reassert committed after restart, the authoritative record, idempotency
  record, needed outbox/checkpoint, and projection-rebuild path must all be in
  the manifest's guarantees. Otherwise the workflow drops to accepted or
  unknown and fails closed.
- Events may be duplicated or redelivered. Consumers deduplicate by event
  identity or the owner-declared scope/version/sequence; a sequence gap uses
  snapshot reconciliation rather than speculative application.

### Representative counterexamples

| Situation | Correct outcome | Forbidden inference |
| --- | --- | --- |
| Retry the same submission with the same key and fingerprint | Return or reconcile the existing workflow's stage and evidence | Create another strategy binding, queue, or apply |
| Gateway crashes before the DAG-diff reply | On restart, inspect DAG Manager using the same operation identity | Treat timeout as failure and send a different diff |
| Activation events arrive reordered or duplicated | Hold the gate, converge with contiguous sequence or snapshot, then ACK/relay | Apply a late unfreeze immediately or claim execution safety from one ACK |
| A local-lite restart loses lightweight-adapter state | The manifest reports weaker recovery and blocks the required action | Preserve an earlier committed or live/promotion eligibility claim |

## Eligibility and qualification

An action such as live promotion, capital apply, or external ordering does not
open from transport success or propagated alone. All of the following are
required.

1. WorldService policy, authority, and governance permit the action.
2. The workflow has the required execution-safe/reconciled evidence.
3. The selected bundle manifest explicitly provides the persistence, event, and
   recovery capabilities required by that workflow.
4. Required operational approval and external-effect guards pass.

This does not make local-lite less useful. It lets a personal user take a
simple, safe backtest/dryrun path while an institutional action path coexists
under the same semantic contract.

The regression authority for a bundle claim is a cross-bundle conformance
fixture. Apply the same strategy, World, duplicate key, and fault scenario
through each bundle's actual service-protocol path, then compare normalized
workflow stages, domain isolation, authoritative state, and
event/reconciliation results. A test stub or loopback process-hosting fixture
only proves its stated scope; it must not be renamed as proof of a no-socket
embedded or restart-safe bundle.

## Delivery sequence and open boundaries

This document is a boundary for follow-up work, not an implementation-complete
declaration.

1. #2107 implements bundle selection, capability manifests, and ownership and
   readiness validation.
2. #2108 makes the stage, idempotency, and unknown/reconciliation rules above
   executable fixtures.
3. Work then proceeds through the service-process contract and conformance
   harness, instance-scoped facade, local supervisor/adapters, local-lite,
   single-host-full, and the distributed foundation.

The following remain explicitly undecided.

- Concrete storage products for lightweight local and production adapters
- Retention, replication, and SLO per durable capability
- Whether downstream SDK/WebSocket consumer ACK belongs in the activation gate
- Qualification criteria for multi-host HA, rolling upgrades, and regional
  failure

Bundle names and DeploymentProfile values do not decide these items implicitly.
Each is decided by the relevant state owner, operating contract, and
qualification fixture; until then, stronger actions fail closed.

{{ nav_links() }}
