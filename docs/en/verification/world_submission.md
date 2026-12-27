# World submission and lost replies

We exercised [M15](../roadmap.md#m15) against the [authoring contract](../contracts/strategy_authoring.md) with the installed Python and Rust SDKs. **At quote 41 the rule is false on `day1@7`. On `gap@7` a required bar is missing.** Evaluation can finish in both cases, with different next steps.

## Reading the first result

The first [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/world.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/world.rs) examples take just a project directory. Follow [installation](../getting_started.md), then run `.qmtl-sdk/bin/python examples/python/world.py .qmtl/py-world` and `cargo run --locked --manifest-path rust/qmtl-sdk/Cargo.toml --example world -- .qmtl/rs-world` against fresh directories. We checked sync and async calls in both local and connected modes for each language. Connected clients do not own the external service processes.

| Observation | Result | Meaning |
| --- | --- | --- |
| `day1@7` | 0–50ms, 6 rows, 5 decisions, 1 duplicate | At quote 41 the 60-bar range of 13 ticks exceeds the 12-tick maximum. `empty` is a valid choice to leave no bid. |
| `gap@7` | Row 1 `unavailable`, `closed.minute`, −1,740,000ms | The first decision needs a missing closed bar. No empty full set is emitted. Fill the gap and evaluate again. |
| Maximum of 13 ticks | Hypothetical command count in evaluation matches recorded commands in simulation | Decision rows match. Evaluation records zero commands and simulation has zero hypothetical commands. No live submission or measured PnL. |
| `campaign("demo", "A")` | `candidate` with complete inputs, review held for a gap | A new request can supply the missing history for review. [Approval and activation](campaign.md) remain separate. |

Use `explain(maker)` in Python or `maker.explain()` in Rust for an offline declaration. Pin a world plan with `world.request(...).explain()` or `world.request(...)?.explain()?`. Inspect history, triggers, build and placement candidates with `details` or `details()`, then call `submit()` on that plan. Python accepts a `Trial` or `Campaign`. Rust preserves the specified action with `world.trial(&trial)?` and `world.review(&campaign)?`.

## Locating inputs and references

- If `gateway/recordings.json` is absent, the example catalog is available. With external storage, use its `gateway` directory. The private file contains `schema=1` and an `entries` array. Each row has `name`, a positive `revision`, a `readers` list of subjects, a boolean `default` and a `recording` in `Recording` format. See the [reader cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/world_submission.json) and [catalog tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_world_authoring.py).
- An explicit empty catalog stays empty. Deleting it cannot authorize an old receipt through a matching example name. [Backup and ownership transfer](services.md) check the catalog and readers. A change to the grant, build, custody or input invalidates confirmation.
- The local project root or the connected profile directory holds `.qmtl-requests-<scope>`. Both SDKs share it for the same project, subject and world. Each `.qref` contains the request ID, submission, canonical plan, source, build and confirmation evidence. Tokens and connection addresses are excluded. Protect the directory because it contains strategy and inline recording data.
- The SDK syncs the file and directory and never overwrites an existing key. It rejects damage, symbolic links and public permissions. The server journal is separate from the client's list of outstanding requests. There is no automatic replication to another host. A known ID allows lookup with current access.

## Recovering after interruption

1. Find the ID in `world.requests()` and use `world.lookup`. An interruption can leave a reference before acceptance. Missing a reply never triggers an automatic resubmission.
2. `summary()` describes the observation in this handle. Use `status()`, `wait()`, `trace()` or `result()` for a fresh authorized read. Resubmitting the same ID leaves a paused run in place. Use `resume()` explicitly.
3. `withdraw()` creates a separate request targeting a simulation. The interrupted example retained one reserved lot after withdrawal. Cancellation still requires acknowledgement.

The [installed check](https://github.com/hyophyop/qmtl/blob/next/scripts/world_checks.py) holds at acceptance, drops the last byte of the reply and kills the Gateway. Each language sends one explicit and one generated ID. The other language recovers all four runs. Each original submission occurs once with zero automatic resends. Additional checks cover read revocation, timeout, cancelling a wait, changed revisions and conflicting placements or actions.

## Cost of confirming a plan

The [comparison](https://github.com/hyophyop/qmtl/blob/next/scripts/world_planning.py) alternates execution order for 512 pairs. Each arm confirms and rechecks the same strategy, 60 bars and 6 rows. The split control calls the strategy validator before the combined check. Canonical plans and confirmation evidence match for every pair.

| Path | Total kernel calls | Total request / response bytes | Two checks p50 / p95 / p99 (ms) |
| --- | ---: | ---: | ---: |
| Split | 2,048 | 6,085,632 / 741,376 | 1.790 / 3.177 / 4.098 |
| Combined | 1,024 | 5,741,568 / 398,336 | 1.573 / 2.613 / 4.540 |

Calls, bytes and median decreased. The p99 increased by 0.442ms. An earlier 64 pairs also showed a p95 increase from 3.214 to 3.423ms. Tail improvement remains unverified.

This sample ran alongside other checks on macOS 26.5.2 arm64, Python 3.11.18 and GHC 9.14.1. Timing includes warm kernel round trips, comparison, instrumentation, logging and buffer flush. SDK explain bodies are 500 bytes by name and 5,749 bytes inline. Timing excludes HTTP, grant lookup, durable file writes and strategy execution. No conclusions about order deadlines or network links follow.

```bash
cabal build exe:qmtl-kernel
export PYTHONPATH="$PWD/python:$PWD"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m pytest -q tests/runtime/test_world_authoring.py
uv run --locked python -m scripts.world_planning
bash scripts/check_install.sh
```
