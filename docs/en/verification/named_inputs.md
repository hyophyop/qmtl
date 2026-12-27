# Connecting inputs by name

The [authoring example](../contracts/strategy_authoring.md) uses [six built-ins](../architecture/sdk.md) to compute the spread, range over finalized bars and inventory after adding the proposed quantity. The `named` functions in [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/composition.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/composition/named.rs) pass the bid first. The ask is bound to `lhs` and the bid to `rhs`, so the first spread is 9−4=5 ticks.

## Declarations and first differences

Bind the eight expressions in the [independent example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/named_inputs.json) by name. Both binding orders produce the same guard and 540 bytes for 30 bars as [direct composition](composition.md). The first quote 41 on `day1@7` meets the range limit of 12 ticks and the limit on adding one lot to the existing one.

| Change | First decision | Same request key |
| --- | --- | --- |
| Enumerate bindings in reverse | Bid intent | Original receipt |
| Swap operand roles | Empty at −5 ticks | `request_conflict` |
| `count=60` | Empty with a range of 13 ticks | `request_conflict` |
| `gap@7` | Unavailable due to a missing required bar | Separate key |

[Installed SDK checks](https://github.com/hyophyop/qmtl/blob/next/scripts/composition_checks.py) exchange files and resubmit the original request. Both directions kept the original receipt. Each direction tested two changes in each language and all eight submissions were refused. The second 41 is a duplicate even with missing history. The consecutive confirmation example resumed after the first decision with versions 1, 1, 2, 3, 4 and 5 and bid intents at 42 and 45. Its simulated commands were one new order and one cancellation request. Both SDKs also produced the same files when feeding subtraction into a [registered calculation](operations.md).

Python checks the reason and location for 17 invalid declarations. Rust checks arity and units at compile time and duplicate names, typos, window sizes and unsupported revisions in files at runtime. A dictionary cannot expose duplicate keys already discarded. Supply external data as pairs.

## Construction and export costs

[Two comparisons](https://github.com/hyophyop/qmtl/tree/next/verification/m21-named) used macOS 26.5.2 arm64, Python 3.11.18 and Rust release builds. Each iteration builds and exports 30-bar and 60-bar strategies and compares the bytes with independent expectations. Four blocks reversed the build order with 64 warmups and 2,048 recorded iterations each. The four input bytes for the lengths and 1,080 output bytes were unchanged, for 8,880,128 bytes across 8,192 iterations per build. Timing includes instrumentation, logging and flushing. Installation, compilation, communication and strategy execution are excluded.

| SDK | p50 / p95 / p99 (µs) | MAX (µs) | Σ (ms) |
| --- | --- | --- | --- |
| Python 1 | 139.458 / 149.917 / 224.000 → 94.542 / 101.292 / 136.542 | 398.250 → 4,358.125 | 1,157.998 → 790.169 |
| Python 2 | 140.250 / 152.959 / 759.416 → 96.209 / 103.292 / 324.792 | 38,961.875 → 23,496.375 | 1,663.983 → 981.154 |
| Rust 1 | 15.000 / 16.584 / 21.375 → 11.708 / 12.833 / 15.542 | 82.834 → 65.708 | 125.244 → 98.099 |
| Rust 2 | 15.125 / 21.708 / 47.292 → 11.875 / 13.625 / 37.333 | 2,429.958 → 4,648.709 | 146.441 → 117.306 |

Python counts depth and size together and reuses the input dictionary. Rust moves the completed expression into the decision. Both comparisons reduced p99 and cumulative time. The Python maximum increased in the first comparison and the Rust maximum increased in the second. The repeat overlapped the full checks and installation build. No live deadline was assessed.

## Reproduction

Use Git history for both revisions and the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md).

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python:$PWD"
  cabal build exe:qmtl-kernel
  export QMTL_KERNEL
  QMTL_KERNEL=$(cabal list-bin exe:qmtl-kernel)
  uv run --locked python -m pytest -q tests/test_named_inputs_contract.py tests/runtime/test_named_inputs.py
  (cd rust/qmtl-sdk && cargo test --locked --test named_inputs && cargo test --locked --doc)
  bash scripts/check_install.sh
  bash scripts/compare_event_edits.sh 2d86a1440f85a435dc72ecd86de4e03d8e220a52 445039277d136cf73a8ed80b7f62035ff3a5b5b1 named
)
```
