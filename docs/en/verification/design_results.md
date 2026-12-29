# Implementation and verification after the design audit

Read the [initial findings](design_audit.md) with [current traceability](../architecture/implementation_traceability.md). The [verification record](progress.md) lists integration commits and CI results. Experiments below use fixed inputs and exclude live orders and field measurements.

## M47

The first [forecast input](../contracts/forecast.md) counterexample put `bidRise@1` directly on the feature port. All six cases requiring a [source and location](https://github.com/hyophyop/qmtl/issues/2248) returned `noncausal_input` with empty context. The kernel preserves the first offending path in operand validation order. The Rust command line now preserves that location too. Both installed clients submit a valid expression with the same key after six refusals. The refusals have no receipt. The corrected forecast is 2/3.

[Verification of existing behavior](https://github.com/hyophyop/qmtl/issues/2249) uses all-rise and all-fall samples of the 50 ms model. Scores are 1 and 0 with targets 8 and 0 respectively. Compare fractions and directions. A label is unavailable just before application. Grading after application leaves the original decision intact. [Forecast checks](forecast.md) cover hold, missing size, other model versions, reopening pre-correction results and revocation.

| Boundary | Check and scope |
| --- | --- |
| Compilation | GHC rejects the delayed expression used as a checked feature in `CoreFeature.hs`. `CoreMixed.hs` tests mixing observations. |
| Runtime | Check all 3,280 paths through depth eight and a pair of offending operands. `test/Time.hs` checks late pure Q41 computation, equal-valued Q42, independent inputs and deadline equality. |
| Transfer | For six refusals the full context costs 592 bytes on the internal pipe. Sending the operand path from the closed syntax costs 334 bytes, including newlines. Reconstruct the same public locations without extra round trips for valid submissions. |

Build a path only on refusal and stop at the first offending input. [M49](../roadmap.md#m49) covers simultaneous application across sources. The byte count does not establish lower latency or backlog.

```sh
cabal test all --test-show-details=direct
bash scripts/check_language.sh
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_forecast_ports.py tests/runtime/test_forecast.py tests/scripts/test_design_audit.py
bash scripts/check_install.sh
```
