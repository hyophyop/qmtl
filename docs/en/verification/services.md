# Starting and diagnosing the data services

Reproduce the single-host tests of [both modes](../architecture/architecture.md) with the [first run](../contracts/first_run.md) inputs and [request rules](../contracts/core_loop.md). A `distributed` client connects to services owned by the operator. In `pseudo-distributed` the project stops only its own children. Both deployments use the same logical DAG and `research` policy.

## Setup and execution

Prepare the [build tools](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md), JDK 25 or 26 and `gh` on POSIX. `QMTL_JAVA` names the absolute Java executable path. The installer verifies the SHA-256 of the public QuestDB 9.4.3 archive and extracts only the module.

```sh
bash scripts/install_questdb.sh "$PWD/.cache/questdb"
export QMTL_QUESTDB_JAR="$PWD/.cache/questdb/questdb.jar"
export PYTHONPATH="$PWD/python"
cabal build exe:qmtl-kernel
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m pytest -q -W error tests/runtime/test_services.py
```

The test starts QuestDB, WorldService, events, DAG Manager and Gateway in that order on private directories and loopback ports. It checks each service before starting the next. Startup failure and normal exit release acquired processes in reverse order. Reopen the same project directory for recovery. Use a separate directory for another exercise. A second owner of one directory receives `project_busy`.

## Configuration and messages

Run individual services with `uv run --locked python -m qmtl_runtime.service --config /absolute/private.json`. The file must be private to its owner. Omitting `--config` reads the same JSON on stdin. See the [actual settings](https://github.com/hyophyop/qmtl/blob/next/python/qmtl_runtime/deployment.py) produced by `Deployment.configuration(role)`. Keep secrets out of arguments, logs and the repository.

| Field | Use |
| --- | --- |
| `role`, `project`, `mode`, `feed` | One of `gateway`, `world`, `dag` or `events`. Specify the project ID, explicit mode and `guided` or `continuous` feed. |
| `root`, `kernel`, `bind` | Private persistent service directory, absolute Haskell executable path and `http://127.0.0.1:PORT`. Duplicate addresses and missing dependencies have no fallback. |
| `dependencies`, `keys` | Gateway uses `world` and `dag`, DAG Manager uses `world` and `events`, and events uses `questdb`. WorldService supplies two empty objects. QuestDB uses an isolated local HTTP port. Every other dependency requires its own credential. |
| `custody`, `diagnostics` | Supply the project custody identifier. The policy rehearsal requires both operator credentials and explicit diagnostics on WorldService. |
| `incoming`, `operator` | Use distinct tokens per principal. Permission changes require a separate operator token. Fault injection is enabled only in tests. |

`POST /v1` checks `Authorization: Bearer …` and `X-Qmtl-Project`. JSON objects have a 2 MiB limit. Duplicate fields and unsupported operator versions are rejected. Send `op=submit` with `request_id`, `world` and a `dag` object from the [DAG examples](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/data_dag.json). Send either `run` or `request_id` with `lookup` or `resume`. Lookup reads the record. Resume reconciles the same run.

In the [operator journal checks](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operator_evidence.json), placement `review` and allocation `plan` carry evidence for multiple consumers or strategies together. These two events use the full message limit. Subscriptions and other control events allow up to 8 KiB per serialized event. Initial configuration allows 32 KiB. Each request and the kernel replay request including the recorded prefix must fit in 2 MiB each. Reject overflow with `message_limit` and preserve the last committed state. No partial record or consumed request key may remain.

For placement, copy the first consumer of the [handoff example](../architecture/placement.md) to four consumers. Give the first 64 candidates enumerated in L, I, R order the same qualifying evidence. A residual backlog for C alone in the last candidate leaves 63 qualified. For allocation, extend the [maximum diversification example](../architecture/portfolio.md) to 32 and 256 periods. Each strategy has deviations +10 and −10 only in its own pair of periods. Equal variances and zero covariances imply equal shares of 150 from the remaining 1,200 once the first eight hit their caps of 50. Of the first strategy's reservation of 320, 270 exceeds the new limit.

Success returns `ok=true` and `value`. Submissions separate the original `receipt` from the current `grant` and `progress`. Failure returns `ok=false`, `stage`, `error`, `next` and evidence in `context`. Look up a lost response with the original ID. A changed definition gives `request_conflict`. Do not submit under a new ID while the original outcome is unknown.

## Faults and recovery

`health` reports process and kernel status. `ready` checks dependencies and individual actions. DAG Manager needs `subject` for `ready`. Gateway reports per-stream positions and eligibility in `streams`. Dependencies without evidence are unavailable.

| Evidence | Allowed actions and recovery |
| --- | --- |
| `storage_unavailable`, `events_unavailable` | New publication and analysis are blocked. Stored results remain readable if WorldService and DAG Manager confirm access. Restore the configured store or log and retry. |
| `waiting_history` | Publishing through 13 while delaying storage of 12 gives maximum 13 and contiguous 11. Publishing remains available. Persist the missing log row to start the pinned subscription. |
| `waiting_input`, `ambiguous` | Wait if no readable stream matches. Narrow the tags and submit a new request ID for multiple matches. A pinned subscription retains its original stream and revision. |
| `read_revoked`, `forbidden` | Restore current read permission and reconcile. Orders and promotion remain blocked in research. |
| `http / invalid_input` | Check the [request body and announced length](../architecture/architecture.md). A short request is rejected before dispatch. |
| `transport / connection_failed`, `gateway / outcome_unknown` | Reconnect and look up the original request ID. In the [interruption test](product.md) the accepted run and its results survived. |
| `kernel / kernel_unavailable` | Inspect the service log and [kernel exchange](../architecture/architecture.md). Reopen the owner and reconcile committed entries with the original request ID before resuming. |
| `policy / permission_changed` | The response is withheld because access changed. A receipt may exist. Look up the same ID under the current permission first. |
| `policy / recovery_required` | Restore the [decision and the current setting](../contracts/core_loop.md) together. Preserve existing revocations. |
| `research_journal / recovery_required` | Compare the original receipts, confirmations and input records for [training, forecasting and grading](forecast.md). Preserve the held IDs and the original revision. |
| `address_in_use` | Check the port and its owner. The runtime never switches ports automatically. |
| `startup_failed`, `startup_exited` | Check the executable and directory permissions. For a child that started and then exited, inspect the logs of the reported `stage`. |
| `startup_timeout` | Check [when readiness is confirmed](../architecture/architecture.md), host load and dependency health. After cleanup, use the original path and request ID for lookup. |
| `services_unavailable` | Check the dependency and address. The runtime never falls back to in-memory storage. |

Per-service SQLite WAL journals retain receipts, policy, input selection and application, source events, subscriptions and acknowledgements. Rows actually read from QuestDB WAL history are compared to the log. The recovery boundary is process restart with retained directories. Each sample has 20 events. Host loss, remote transport, indefinite retention, processing deadlines and live approval are outside this test. See the [verification record](progress.md) for stage-specific scope.

## Per-source evidence and handoff trial

Use the [independent handoff case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/storage_handoff.json) with the same inputs in both SDKs and both modes. Project, stream, provider and data version distinguish sources. Changing only the producer generation continues the same source position. The application key pairs a run with a source sequence number. Identical redelivery has no second effect.

- Record write acceptance, observation of the durable log commit, the first matching QuestDB read, receipt by the consumer, observation of the application commit and persistence of the acknowledgement at the source separately. Each timestamp is an owner's observation. Do not infer ordering across clocks. Compare causal order on the same host, mark wall clock reversal and missing observations, and leave missing historical times unset.
- Retain the source when storage lags. Pin the history cut at a contiguous read position. Log delivery of a new event and its visibility in QuestDB can progress independently. If acknowledgement is interrupted just after the effect commits, reconcile the same inputs and results and continue acknowledgement alone.
- Test producer ownership separately after publishing through 13 and before subscribing. A mismatch with the current generation rejects the operation regardless of content. Under the current generation, the same sequence and payload are duplicates, different payloads conflict and writes above a gap are held. Advance the generation once per transfer and once per restart. Reject late transfers. Do not enable writes from restored copies without evidence of the latest generation.
- Map only addresses, generated identifiers and process numbers when comparing functionality. Preserve original times, order, versions, authorization, errors, acknowledgements and each measured interval. D1 does not specify strategy deadlines.

## Operator configuration and storage relocation

The default directory and a dedicated volume use the same services and adapters. After [installation](../getting_started.md), run these commands with two fresh paths. Both SDKs can read the configured location. While services are running, another local owner cannot open it.

```sh
qmtl-runtime provision --project .qmtl/analysis --data .qmtl/volume
qmtl demo --project .qmtl/analysis
qmtl-rs trace --project .qmtl/analysis --id analyze
qmtl-runtime backup --project .qmtl/analysis --to .qmtl/offline
qmtl-runtime relocate --project .qmtl/analysis --snapshot .qmtl/offline --to .qmtl/moved
qmtl trace --project .qmtl/moved --id analyze
```

`inventory.json` records startup order, bound addresses, storage, retention, service fingerprint and kernel path and SHA-256. Addresses become historical upon shutdown. Dedicated storage uses `volume.json` and `layout.json` to check the project and owning path. The launcher copies the kernel to `artifacts/<sha256>/` and verifies it. The default directory uses the installed kernel. Internal services verify the running build in addition to the project and per-peer credential. Internal requests to individual services require `X-Qmtl-Artifact`.

| Owner | Authoritative record | Recovery and limits |
| --- | --- | --- |
| Project or operator | `identity.json` and volume binding | Retain the private directory and file locks. Secrets stay out of backups. Loss of credentials or the authoritative source blocks relocation. |
| Gateway | Subject, request, logical definition, run, acceptance and commit observation in `gateway/state.sqlite` | Separate the original receipt from current permissions. Compare submitted and current builds via `trace`. |
| WorldService | Read policy and version in `world/state.sqlite` | Revoked research reads remain denied after restoration. The service grants no order authority. |
| DAG Manager | Definitions, catalog, pinned inputs, application keys, outputs and delivery observations in `dag/state.sqlite` | Trace rechecks inputs and calculations. If application committed, resume the source acknowledgement. |
| Events | Source rows, generations, cut and application acknowledgement in `events/state.sqlite` | Increment generation on restart and transfer. Block gaps, conflicts and stale producers. |
| QuestDB | `qmtl_quotes_v1` under `questdb/db` | Rebuild from the event log. Separate acceptance from actual visibility and check the contiguous cursor during recovery. |

Keep SQLite files and WALs together. Project retention has no automatic expiry. This configuration covers bounded data in a retained research project. M4 advances schema 1 to 2. M5 advances 1 and 2 to 3. Absent timestamps remain unmeasured. Never reopen a migrated journal with an older binary or roll back selected journals. Reconcile mixed services, unknown versions and missing journals before use.

The M7 build advances all four journals to schema 7. The world preserves prior [read permissions](../contracts/core_loop.md) and revisions. The Gateway keeps the schema 6 receipt bindings intact. For older versions, it binds only surviving records and recomputes the plan from the original definition on read. This cannot recreate lost receipts or issue new execution grants. Reconcile against an independent backup before migration. The [product review](product.md) tests interruption and resumption in separate projects.

The [M8 migration contract](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operator_upgrade.json) advances all four journals to schema 8. World checks the original operator requests and replies against their targets and transitions. It commits the evidence and version together. A failed migration retains the earlier version for that journal. Reconcile missing evidence against the original and backup before retrying with the same new build. Never infer missing evidence. Older builds cannot reopen a partially or fully migrated project. Verify withdrawals, late notices on existing orders and application checkpoints after migration. Recording authority does not transfer to a new build.

`backup` acquires project and service locks on the stopped source, copies four journals with the SQLite backup API and checks integrity and content and schema fingerprints. `relocate` requires a match with the current source before staging a copy and fresh credentials. It persists `retired.json` at the source before allowing the destination to activate. Retry with the same arguments after interruption in this window. If the source is still active, leave the staged target closed and retry with a fresh path. Issue a new profile and reconcile visibility, application and acknowledgement with `trace`. Starting a backup alone, reusing the retired address and operating copies concurrently are unsupported. This procedure does not detect arbitrary administrator tampering or a rollback of the entire disk.

## External Gateway and trials

`serve` binds to loopback by default. For another host, specify a restricted interface IPv4 address and the client-facing name. The certificate must cover both the bound IP and the advertised name. The operator supplies the variables below, providing the chain, private owner-only key and one trusted CA as files. Internal ports remain on loopback on the operator host.

```sh
qmtl-runtime serve --project .qmtl/external --profile .qmtl/remote.json \
  --tls-listen "$BIND_IP" --tls-host "$GATEWAY_HOST" \
  --tls-cert "$CHAIN_FILE" --tls-key "$KEY_FILE" --tls-ca "$CA_FILE"
```

The profile contains a token. Deliver it only to the intended user over an authenticated channel and keep it private. Shutdown removes the original profile created by the operator. Manage distributed copies and server credentials separately. SDKs verify the Gateway name and certificate, mode, project, protocol 2 and required features. Use `ready` to check ownership, reachability per service and operation limits. No automatic fallback occurs on address, authorization or feature errors.

```sh
bash scripts/check_install.sh
uv run --locked python -m scripts.check_guest
```

The first command tests four combinations of installed SDKs and real services, dedicated volumes and faults. The second is a separate Docker Desktop trial. The Linux guest builds from the client wheel and Rust package, mounting only a short-lived read-only test profile. The guest must reach host loopback through `host.docker.internal`. The host private key and project stay on the host. Compare the same receipt and results across disconnects, reconnects, lost replies and interruptions. See the [verification record](progress.md) for the environment and untested scope.

## Policy decisions in both modes

Only in the isolated operator rehearsal, pass a [bar observation cut](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/d3_boundaries.json) or one [approval or revocation case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/authority.json) to `policy_check`. WorldService reports a selected close or an unavailable reason, an institutional approval scope decision, or an executor revocation decision. D3, D4 and D5 follow the references in the [approved design](../design/README.md). Compare identical inputs with independent expectations for each mode and installed SDK. This inspection must not create a decision, confer execution rights or access a real account. Operator diagnostics are isolated from regular submissions.
