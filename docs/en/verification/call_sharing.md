# Sharing identical registered calculations within an event

The `repeated` examples in [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/operations.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/operations.rs) add one tick to the spread, halve it and round down. Private state and the decision both read this result. To [share the call](../architecture/sdk.md), use `repeated().share_calls()` in Python or `repeated()?.share_calls()?` in Rust. Use `separate_calls` to restore the original declaration.

## First difference in calls and commands

The [independent case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/call_sharing.json) skips duplicate quote 41. The first 41 needs one registered calculation instead of two. Quote 42 gets its own key even with the same argument of 6. Changing the expression tree or the operation version preserves both calls. Two nested operations on quote 41 demand 6 then 3. An unselected branch or missing window generates no outer call.

| Row | Quote | Argument → result | Prior → committed version | Intent | Simulated command |
| --- | --- | --- | --- | --- | --- |
| 1 | 41 | 6 → 3 | 0 → 1 | Empty | None |
| 2 | 41 | — | 1 → 1 | Duplicate | None |
| 3 | 42 | 6 → 3 | 1 → 2 | Bid | New request O8 |
| 4 | 43 | 5 → 2 | 2 → 3 | Empty | Cancellation request C9 |
| 5 | 44 | 6 → 3 | 3 → 4 | Empty | None |
| 6 | 45 | 6 → 3 | 4 → 5 | Bid | Await cancellation confirmation |

[Installed checks](https://github.com/hyophyop/qmtl/blob/next/scripts/sharing_checks.py) switched languages for authoring and editing, verifying ten original and five shared calls. Recovery in each direction stopped before the first reply and just after committing it. All four recoveries retained five calls and two simulated commands and returned the same receipt on repeated resume. Both installations rejected 14 invalid policies and preserved the files. The [response test](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_call_sharing.py) ignored a reply from another run and one arriving 1ms late, accepting only the first matching reply on the original deadline.

## Local costs

In the [comparisons](https://github.com/hyophyop/qmtl/tree/next/verification/m22-sharing), A is `d5d63f89394b5d19107bc47f7b5ed6a035bfa380` and B is `1d0a3396502185dbf5be394048894407043140ef`. Each row ending in 1 compares the original declaration to the previous implementation. Replacing only the kernel in A1 increased p99. Profiling identified the cost of rebuilding complete responses to check stored evidence. B1 replaces both kernel and owner. Recovery checks the operation, arguments, result and receipt time against a key reconstructed from the prior state. Every response, stored row and command matched. Each row ending in 2 compares sharing off and on for its implementation. Decisions, state and commands matched throughout.

| 96 × 256 | p50 / p95 / p99 (ms) | MAX (ms) | Σ (ms) |
| --- | --- | --- | --- |
| A1 | 36.788 / 39.787 / 41.095 → 36.850 / 39.746 / 43.077 | 44.195 → 45.194 | 9,493 → 9,516 |
| A2 | 36.951 / 39.842 / 42.451 → 25.388 / 27.484 / 28.570 | 43.328 → 29.666 | 9,534 → 6,533 |
| B1 | 38.427 / 41.837 / 43.128 → 32.302 / 35.682 / 37.477 | 44.392 → 38.717 | 9,929 → 8,354 |
| B2 | 32.791 / 36.502 / 40.944 → 23.298 / 26.961 / 28.371 | 54.377 → 35.778 | 8,492 → 6,081 |

Per 96 quotes, sharing changed calls from 192 to 96, kernel requests from 14,351 to 14,407B, kernel responses from 60,431 to 53,191B and result size from 77,526 to 61,888B. Stored frame payloads fell from 74,814 to 59,176B. Authority calls remained at 98 and SQLite changes at 389. Kernel traffic, result size and stored bytes describe different boundaries and cannot be added.

## Reproduction

Build each version on macOS 26.5.2 arm64 with Python 3.11.18. Set `OLD_KERNEL` and `OLD_RUNTIME` to the previous executable and trusted `python/qmtl_runtime` directory. Omit `--before` for A1. Each arm establishes a reference and warms up three times before 256 alternating pairs.

```sh
export PYTHONPATH=python
kernel="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m scripts.operation_probe "$kernel" --pairs 256 --events 96 \
    --previous-kernel "$OLD_KERNEL" --before "$OLD_RUNTIME"
uv run --locked python -m scripts.operation_probe "$kernel" --pairs 256 --events 96 --sharing
```

Timing begins after request preparation. It includes the kernel pipe, in-memory journal and authority checks, commit and verification, result comparison and flushing a temporary log. Virtual reply delay is 0ms. Durable disk, HTTP, network and venue latency and real orders were outside the test. These results cannot qualify a 5ms deadline.
