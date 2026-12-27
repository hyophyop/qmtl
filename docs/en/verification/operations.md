# Checking registered operations and resuming after interruption

[M17](../roadmap.md#m17) covers floor division in ticks and the consecutive confirmation handler from the [authoring examples](../contracts/strategy_authoring.md). The [registration contract](../architecture/sdk.md) bounds computation and invocation. [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/operations.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/operations.rs) define those two examples and two variations. Registration sends specifications and check cases. Arbitrary function bodies stay local. The Python decorator requires readable function source.

## Results to compare

| Operation | Check | Declaration size |
| --- | --- | ---: |
| `desk.half_edge@1` | −3 ticks divided by 2 gives −2 ticks | 522 bytes |
| `lab.third@1` | The same input divided by 3 gives −1 tick | 517 bytes |
| `desk.confirm_bid@1` | Buy intent for one lot each at 42 and 45 | 558 bytes |
| `lab.confirm@1` | Two lots each at the same events | 553 bytes |

1. Register with `world.register` and read with `world.registry` in the other language. Inspect meaning, builds and work by placement through `explain`. Each placement takes one kernel exchange for the recording. The separate worker starts one extra process. `elapsed_ns` is unmeasured. Submitting an unregistered operation reports `no_artifact` at `edge` or `handler`.
2. [Ten events from two markets](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operations.json) yield four calls after excluding peer arrivals, duplicates and unequal times. A time mismatch prevents both a decision and state changes even when the buy branch omits the peer. `day1@7` makes five calls after excluding duplicate 41 and determines state and buy intent together. `gap@7` makes no handler call.
3. The [installation check](https://github.com/hyophyop/qmtl/blob/next/scripts/operation_checks.py) compares bytes, graphs, registered builds, simulated commands and final state for all four declarations in both directions. Restart the Gateway after registration. Stop the DAG Manager after storing the first call or committing the first result, then resume by the original key in the other SDK. A further resume returns the same run and commands.
4. [Response checks](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_operations_pending.py) select only row six of seven and row twenty of the expanded 21. The recording executor models a response arriving at application time. Separate tests inject responses at the start, at the deadline and after it. No real 5ms execution guarantee follows.

Kernel rows are provisional until checked. The DAG Manager saves the pending key and recomputes results from the arguments. A match commits the result, state, simulated command and next position together. Before resumption it checks the full committed prefix against the input and build. Tests include [corruption, mixed evidence and duplicate fills](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_operations.py). Recalculation and committed transition counts can differ.

## Cost of checking the stored prefix

On macOS 26.5.2 arm64, Python 3.11.18 the [comparison tool](https://github.com/hyophyop/qmtl/blob/next/scripts/operation_probe.py) used the same 96 synthetic quotes and confirmation handler for three warmups per version and 256 alternating pairs. Timing includes the recording owner, kernel pipes, in-memory SQLite, fixed authority replies, full output and stored row checks, clocks and a flushed log. The full suite was running concurrently. HTTP, physical disk sync, live feeds and orders are excluded.

| 96 events | p50 | p95 | p99 | Cumulative |
| --- | ---: | ---: | ---: | ---: |
| Serialize every prefix | 66.733ms | 116.829ms | 161.341ms | 19.282s |
| Append new rows | 32.994ms | 69.454ms | 119.327ms | 10.025s |

Each version exchanged 3,666,176 kernel request bytes and 14,390,016 reply bytes. Both had 98 authority calls, 389 SQLite changes and 65,073 bytes of output excluding host timestamps per run. Reads and recovery still independently serialize the entire prefix. Both pairs at the 1,024-event limit also matched. This boundary check is too small for percentile estimates.

Run `PYTHONPATH=python uv run --locked python -m scripts.operation_probe "$(cabal list-bin exe:qmtl-kernel)" --pairs 256 --before <original-python/qmtl_runtime>` using the directory from the `Bind typed portable functions` commit in this repository. Omit `--before` to run the same version twice.
