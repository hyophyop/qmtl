# Install and check your first mean

Run the [two-DAG sample](contracts/first_run.md) without trading keys, an exchange, manual backfill or separately configured services. The example uses the `research` world. Reopen the same project to continue with its existing requests and results.

## Installation

The current research packages are built and checked on the same host. Use GHC 9.14.1, Cabal 3.18.2.0, `uv`, `gh` and the Rust toolchain from the [development tools](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md). Run the commands at the root of a clean POSIX checkout. Provide `java` from JDK 25 or 26. Set `QMTL_JAVA` to its absolute path when another version is the default.

```sh
bash scripts/install_questdb.sh "$PWD/.cache/questdb"
export QMTL_QUESTDB_JAR="$PWD/.cache/questdb/questdb.jar"
cabal update
cabal build exe:qmtl-kernel
uv run --locked python scripts/build_research_wheel.py
uv venv --python 3.11 .qmtl-sdk
uv pip install --python .qmtl-sdk/bin/python --no-index dist/qmtl_research-*.whl
cargo install --locked --debug --path rust/qmtl-sdk --root "$PWD/.qmtl-sdk"
export PATH="$PWD/.qmtl-sdk/bin:$PATH"
unset QMTL_KERNEL QMTL_QUESTDB_JAR
```

The wheel contains the Python SDK, local services, Haskell kernel and verified QuestDB module. There are two runtime prerequisites after installation, Python 3.11 or later and Java. The Rust example uses the Rust client and the same service launcher. The local example requires zero manually managed servers, ports or tokens. These local packages are not published to a registry.

For a first strategy decision, start with [the world example](verification/world_submission.md). Its `paper` world only uses recordings.

## First two submissions

```sh
qmtl demo --project .qmtl/python
qmtl-rs demo --project .qmtl/rust
```

Each command submits `publish` and `analyze` once in a separate project. Inspect `value.publish.progress` for the stream, version, tags, tick unit, first three rows, `published=13` and `contiguous=13`. The `binding.stream` in `value.analyze.progress` matches the first stream. `duplicates` contains 12 and 13. Each `results` row holds the sequence, spread and sum over the last three observations. The first two sums are `null`. Row `[14,4,9]` has a mean of `9 / mean_denominator = 3` ticks. Completion yields 20 spreads and 18 means. `ok` reports request handling. `progress.complete` reports run completion.

Read the [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/first_run.py), [async Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/async_sessions.py) [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/first_run.rs) and [async Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/async_sessions.rs) examples. Both languages expose `Session` and `AsyncSession` with per-instance connections. Use the async API inside Tokio. You can also run CLI commands `publish` and `analyze` separately in one project. With `--feed continuous` the publisher advances before subscription and the history cut may vary.

## Lookup and recovery

```sh
qmtl lookup --project .qmtl/python --id analyze
qmtl-rs lookup --project .qmtl/rust --id analyze
qmtl resume --project .qmtl/python --id analyze
qmtl-rs resume --project .qmtl/rust --id analyze
qmtl trace --project .qmtl/python --id analyze
qmtl-rs trace --project .qmtl/rust --id analyze
```

You may replace `--id` with `--run` and the value of `receipt.run`. Retrying the same logical definition under the same project, principal and request ID returns the original receipt and current progress. Use a different directory for another exercise. Retain `identity.json` and the service state in that directory. Keep them private and out of commits. The default launcher starts its own children and releases them in reverse order.

| Observation | Next action |
| --- | --- |
| `address_in_use`, `project_busy` | Check the port and project with the current owner. Use the existing session or a separate project directory. |
| `startup_failed`, `startup_exited` | Check the executable and directory permissions for the reported `stage`. If the process started and then exited, inspect its service log. |
| `startup_timeout` | The [readiness deadline](architecture/architecture.md) passed without a confirmed reply. Check host load and service health. After cleanup, reopen the same path and look up the original ID. |
| `recovery_required` at `stage=receipt` | Reconcile the [original receipt](contracts/core_loop.md) with the submitted definition. Restore the evidence and resume with the same ID. |
| `waiting_history`, `gap`, `conflict` | Inspect publication, contiguous history, application and missing sequence. Restore the same source and resume. Never substitute another session's data. |
| `ambiguous`, `waiting_input` | Narrow the tags with a new definition and ID, or wait for a readable publication. |
| `outcome_unknown`, `request_conflict` | Look up the original ID and retry its definition. Do not repeat an uncertain effect under a new ID. |
| `read_revoked`, `forbidden` | Restore read access before resuming. The example disallows orders and live promotion. |
| `unsupported_ir`, `unsupported_operation` | Check the [supported operators and versions](architecture/sdk.md). |

## Connecting to external services

On one host, have the operator run this first. Use the same installation path in both shells.

```sh
qmtl-runtime serve --project .qmtl/operator --profile .qmtl/operator.json
```

In the second shell, submit the same definition and look it up with the other SDK.

```sh
qmtl demo --profile .qmtl/operator.json
qmtl-rs lookup --profile .qmtl/operator.json --id analyze
```

The operator services and data survive client exit. Stopping the operator with `Ctrl+C` removes the connection file it created. Keep the profile private to its owner. See [service settings](verification/services.md) and the [verification record](verification/progress.md) for tested faults. Reproduce the complete installation test with `bash scripts/check_install.sh`.

## Source positions and external access

Read `published`, `contiguous`, `applied` and `ack` in `value.progress.trace` returned by `trace`. All four reach 20 in the completed first example. Each item in `events` contains the input, output and observed timestamps. `request` identifies the build and time of initial acceptance. Missing observations or a clock reversal can make `complete_evidence` false. Keep the original request ID on retry.

Use a separate Python environment for a remote client.

```sh
uv run --locked python scripts/build_research_wheel.py --client-only
uv venv --python 3.11 .qmtl/client
uv pip install --python .qmtl/client/bin/python --no-index dist/qmtl_client-*.whl
.qmtl/client/bin/qmtl ready --profile .qmtl/operator.json
qmtl-rs ready --profile .qmtl/operator.json
```

On a remote host, install the operator-issued TLS profile at that private path. After checking the address, CA, project and permission, use `--profile` with the same `demo` and `trace` commands. Check the profile and external services if readiness fails. The [operator guide](verification/services.md) covers certificates, dedicated volumes and offline relocation.

## Strategy review and reconciliation

Next, [write and submit a strategy in Python or Rust](contracts/strategy_authoring.md). [Read a run](verification/run_rows.md) to see a quote on one market trigger a bid on another, inspect a decision without a command and reopen the same run. After editing a strategy, [find the first state difference](verification/comparison_state.md).

Use the same research wheel to [evaluate, approve and stop B1](verification/campaign.md). Authors and operators use distinct requests and send no external orders.

[Reproduce training, a decision and its grade](verification/forecast.md) to inspect the model, score and proposed change after accounting for outstanding orders.
