# Editing bar, two-market and signal strategies

After [writing a strategy](../contracts/strategy_authoring.md), change a condition or an output in the other language and submit it to the same world. `goal` and `pair` in [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/event_rules.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/event_rules.rs) match the expanded templates. `with_condition` replaces the outer condition and infers the required ports again. The original declaration remains intact. The [strategy IR](../architecture/sdk.md) defines the formats and expiry rules.

## First changed decision

The results match the [independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/event_rules.json). Rows start at 1. Simulated commands confer no approval and count as no fills.

| Declaration | Original | Single change |
| --- | --- | --- |
| Closed bar A | Hold the provisional bar, target 8, ignore the duplicate, correct to 0, target 8 | Changing `threshold` from 9 to 10 first produces 0 on row 2. Changing the fallback from 0 to 1 first affects the correction on row 4. |
| Two-market M | The gaps are unavailable, 1, 2, 1 and unavailable. Only row 3 requests one lot in X at 4 ticks. | Raising the minimum from 2 to 3, reducing lifetime from 100 to 50ms or reversing simultaneous arrivals each removes the command on row 3. Raising the price by one tick yields 5 ticks on row 3. |
| Observed `netEdge` | Hold before the signal and at expiry at 10ms. Rows 3 and 5 compare 4 and 5 ticks. | Replacing the maximum of the signal and 0 with the minimum yields 5 and 6 ticks. The only new request `O8` moves from row 5 to row 3. |

- With a quote and one lot initially held, A requests seven lots for a target of eight. Correction produces cancel request `C9`. Seven lots remain reserved until confirmation. The quote review policy refuses targets at `review.policy`.
- Keeping the price or letting the input expire preserves the standing order in M. We checked Y’s existing order, fills and shared limit separately. The first four rows produce `candidate`. Including the expired fifth row gives `evaluation_failed`. Both reviews send zero orders.
- The old filter preserves named inputs, units, expression tree and revision. Original, reversed and repeated operands produce 5, −5 and 0 ticks. Out-of-range integers fail at the overflowing intermediate step.

## Packages and recovery

With the same meaning and request key both SDKs retrieve the original receipt. Changing meaning under the same key yields `request_conflict`. We changed the conditions of A and M in both directions four times and checked 14 invalid declarations per language. All 28 refusals preserved the file. Failed feature negotiation prevents submission of the new form.

In each direction we stopped DAG Manager at row 2 for A, row 3 for M and row 3 for the filter. After restart the other SDK looked up and resumed the original run. All **six recoveries** preserved the receipt and prefix. Repeating resume kept final rows and commands unchanged. Hypothetical evaluation commands matched the recording simulation. There were no venue transmissions.

## Editing costs and execution requests

We used macOS 26.5.2 arm64, Python 3.11.18, Rust 1.100.1 release and GHC 9.14.1. The [measurement summaries](https://github.com/hyophyop/qmtl/tree/next/verification/m19-events) compare the [first implementation](https://github.com/hyophyop/qmtl/commit/3cf17545cc13c75e0155890efd60c969d3180b52) with the [revision that removes repeated conversions](https://github.com/hyophyop/qmtl/commit/9a52dd7826def5f55a14e7ee188403aef90e4cac).

Each iteration reads the three declarations, edits outputs and the filter, and exports them. Four blocks varied build order. Each ran 64 warmups followed by 2,048 samples. Reads plus writes were 2,306 bytes per iteration and 18,890,752 bytes per build. Timing includes byte checks, instrumentation, log writes and flushes. It excludes installation, process startup and networking.

| SDK | p50 / p95 / p99 (µs) | Maximum (µs) | Total (ms) |
| --- | --- | --- | --- |
| Python | 177.459 / 194.791 / 243.125 → 155.958 / 174.625 / 238.958 | 4,845.875 → 7,716.459 | 1,503.857 → 1,323.952 |
| Rust | 47.250 / 55.125 / 62.291 → 34.250 / 43.709 / 55.292 | 693.083 → 4,831.292 | 396.196 → 299.296 |

Total time fell in both SDKs, while the maxima increased. The SDK keeps the original and receipt evidence. The execution request uses a shorter template only after equivalence checks. The receiver parses it again and verifies the confirmed plan.

The [execution comparison](https://github.com/hyophyop/qmtl/blob/next/scripts/event_probe.py) covers request decoding, plan comparison, incremental replay, full response equality and flushing the measurement log. For each declaration we alternated order for 2,048 pairs after four warmup pairs. Request size is the JSON body with fixed subject and run IDs. Both kernel round trips include frame newlines. SDK preflight, HTTP, authorization reads, service journals and external sends are excluded.

| Five rows | Execution request (B) | Kernel request / response (B) | p50 / p95 / p99 (µs) | Total (ms) |
| --- | --- | --- | --- | --- |
| A | 1,275 → 1,212 | 999 / 2,189 → 936 / 2,189 | 251.2 / 361.2 / 463.1 → 241.8 / 342.8 / 435.6 | 549.650 → 525.111 |
| M | 1,649 → 1,383 | 1,373 / 2,909 → 1,107 / 2,909 | 279.3 / 384.6 / 430.8 → 259.6 / 361.7 / 411.8 | 603.351 → 563.453 |

A separate 1,024 pairs yielded p99 of 450.7→455.0µs for A. The edited A and M and both filters have identical bodies in both arms. Even with identical bodies, edited M had p99 of 513.6→525.2µs. These measurements establish no tail improvement or live deadline qualification.

## Reproduction

Use the [build environment](../contracts/first_run.md) and Git history containing both revisions. The last two commands rerun additional comparisons. Timings depend on host load.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python:$PWD"
  cabal build exe:qmtl-kernel
  export QMTL_KERNEL
  QMTL_KERNEL=$(cabal list-bin exe:qmtl-kernel)
  uv run --locked python -m pytest -q tests/test_event_rules_contract.py tests/runtime/test_event_rules.py
  (cd rust/qmtl-sdk && cargo test --locked --test event_rules && cargo test --locked --doc)
  bash scripts/check_install.sh
  bash scripts/compare_event_edits.sh 3cf17545cc13c75e0155890efd60c969d3180b52 9a52dd7826def5f55a14e7ee188403aef90e4cac
  uv run --locked python -m scripts.event_probe --pairs 2048
)
```
