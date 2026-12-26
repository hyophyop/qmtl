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
| `incoming`, `operator` | Use distinct tokens per principal. Permission changes require a separate operator token. Fault injection is enabled only in tests. |

`POST /v1` checks `Authorization: Bearer …` and `X-Qmtl-Project`. JSON objects have a 2 MiB limit. Duplicate fields and unsupported operator versions are rejected. Send `op=submit` with `request_id`, `world` and a `dag` object from the [DAG examples](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/data_dag.json). Send either `run` or `request_id` with `lookup` or `resume`. Lookup reads the record. Resume reconciles the same run.

Success returns `ok=true` and `value`. Submissions separate the original `receipt` from the current `grant` and `progress`. Failure returns `ok=false`, `stage`, `error`, `next` and evidence in `context`. Look up a lost response with the original ID. A changed definition gives `request_conflict`. Do not submit under a new ID while the original outcome is unknown.

## Faults and recovery

`health` reports process and kernel status. `ready` checks dependencies and individual actions. DAG Manager needs `subject` for `ready`. Gateway reports per-stream positions and eligibility in `streams`. Dependencies without evidence are unavailable.

| Evidence | Allowed actions and recovery |
| --- | --- |
| `storage_unavailable`, `events_unavailable` | New publication and analysis are blocked. Stored results remain readable if WorldService and DAG Manager confirm access. Restore the configured store or log and retry. |
| `waiting_history` | Publishing through 13 while delaying storage of 12 gives maximum 13 and contiguous 11. Publishing remains available. Persist the missing log row to start the pinned subscription. |
| `waiting_input`, `ambiguous` | Wait if no readable stream matches. Narrow the tags and submit a new request ID for multiple matches. A pinned subscription retains its original stream and revision. |
| `read_revoked`, `forbidden` | Restore current read permission and reconcile. Orders and promotion remain blocked in research. |
| `startup_failed`, `services_unavailable` | Check the affected port, executable, directory permissions and dependency. There is no fallback address or in-memory substitute. |

Per-service SQLite WAL journals retain receipts, policy, input selection and application, source events, subscriptions and acknowledgements. Rows actually read from QuestDB WAL history are compared to the log. The recovery boundary is process restart with retained directories. Each sample has 20 events. Host loss, remote transport, indefinite retention, processing deadlines and live approval are outside this test. See the [verification record](progress.md) for stage-specific scope.
