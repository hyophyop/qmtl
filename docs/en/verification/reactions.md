# Quote and fill decisions and state recovery at expiry

The [SDK examples](../contracts/strategy_authoring.md) distinguish quote decisions from decisions after a fill. In both [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/event_rules.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/event_rules.rs), `reactions` reads posted inventory on a new fill and uses the previous confirmation to bid on a quote. At expiry it forgets confirmation and retains the history of a fill. See the [strategy IR](../architecture/sdk.md) for the rules.

## Change one state selection

Replace `reset_on_expiry("cold", "armed")` or `reset_on_expiry(["cold", "armed"])` with a selection of just `cold`. Export the original and edited declarations, open them in the other SDK and submit them on the same data. Changing the reset selection changes the graph. The same request key cannot replace it.

| Rows | Event | Version | Expected with the original selection |
| --- | --- | --- | --- |
| 1–2 | Quotes 41 and 42 | 1, 2 | The second quote requests O8 for two lots. |
| 3–6 | Partial fill, duplicate, old timer and cancellation confirmation | 3 | Inventory is one when requesting C9. Neither the duplicate nor timer 41 writes state. Confirmation releases the remaining lot. |
| 7–8 | Clock advance to 110ms and redelivery of timer 42 | 4 | Restore `armed=false` and `cold=true`. Preserve `filled=true`. |
| 9–10 | Quotes at 110 and 120ms | 5, 6 | Row 10 requests O10 for two lots. Resetting only `cold` moves this to row 9. |
| 11–13 | Expiry, partial fill and cancellation confirmation | 7, 8, 8 | Reservations after C11 are 2→1→0 lots. With no current quote the fill branch still reads inventory of two. |

[Independent calculations](https://github.com/hyophyop/qmtl/blob/next/tests/test_reactions_contract.py) check every decision, state, inventory, reservation and command. If row 9 arrives first at 110ms the expiry in row 7 does not occur. If the next quote arrives at 111ms a single expiry at 110ms precedes it. Omitting the reset list leaves version 3 immediately after expiry.

## Interruption and recovery

The [installed SDK checks](https://github.com/hyophyop/qmtl/blob/next/scripts/reaction_checks.py) switch languages for reading, editing and evaluation and stop the DAG Manager after committing row 2 or 7 in recording simulation. All four recoveries across both directions preserved the receipt and prefix. The 13 rows and four simulated commands matched evaluation across repeated resumes. Each language refused eight invalid declarations and preserved the original files.

A separate test selected a registered calculation for the first time on row 10 and stopped before its reply. The pending request bound version 5 to row 10. It committed once on resume. The public rows show arguments, results and call keys. The request journal shows the pending state version.

## Editing and replay costs

[Measurement summaries](https://github.com/hyophyop/qmtl/tree/next/verification/m20-reactions) use macOS 26.5.2 arm64, Python 3.11.18 and Rust release builds. Each iteration reads, changes the reset list to `cold` and exports two programs with 3 and 32 states. Input and output total 4,668 bytes per iteration and 38,240,256 per implementation. Timing includes byte checks, logging and flushing. Four blocks reverse the order of builds with 64 warmups and 2,048 recorded iterations each.

| SDK | p50 / p95 / p99 (µs) | MAX (µs) | Σ (ms) |
| --- | --- | --- | --- |
| Python | 489.333 / 532.875 / 619.208 → 363.959 / 409.917 / 509.083 | 3,005.417 → 2,038.875 | 4,040.293 → 3,022.575 |
| Rust | 61.125 / 64.459 / 71.500 → 49.917 / 53.958 / 67.500 | 225.709 → 148.667 | 499.095 → 412.075 |

Python validates the update list together. Rust checks ownership against sorted state names and reuses expressions independent of the edit. Rust p99 increased from 70.375 to 79.125µs on the first revision (7af4d1f8). The table shows the second comparison after removing extra copies during name validation. Host load and maxima may vary.

All replies matched for 1,024 incremental replay pairs on the previous 96 quotes in the M19 and M20 kernels. Requests and replies were unchanged at 13,985 and 44,321 bytes. p50 was 2.391→2.364ms and p99 was 3.384→3.197ms. The 13 rows above matched for 2,048 pairs of M20 reference and incremental runs with requests of 1,966→1,968 bytes, replies of 6,414 bytes, p50 of 340.625→340.667µs and p99 of 511.750→509.875µs. Each comparison alternated order after seven warmup pairs. Timing includes encoding, newline framing, local process round trips, reply checks and log flushing. Installation, startup, the gateway, live data, orders and live deadlines are outside these measurements.

## Reproduction

Use the [build environment](../contracts/first_run.md) and Git history including both revisions. To compare the previous quotes, replace `--reactions` in the last command with `--before PATH` pointing at a separate M19 (f8c2a5ec) kernel and use `--pairs 1024`.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python:$PWD"
  cabal build exe:qmtl-kernel
  export QMTL_KERNEL
  QMTL_KERNEL=$(cabal list-bin exe:qmtl-kernel)
  uv run --locked python -m pytest -q tests/test_reactions_contract.py tests/runtime/test_reactions.py
  (cd rust/qmtl-sdk && cargo test --locked --test event_rules && cargo test --locked --doc)
  bash scripts/check_install.sh
  bash scripts/compare_event_edits.sh 6694b54638f4ff5991b789bc07a042419df7942e 5cec243814578c2f1f7d10dd7332ec63e4e707ae reactions
  uv run --locked python -m scripts.composition_probe "$QMTL_KERNEL" --reactions --pairs 2048
)
```
