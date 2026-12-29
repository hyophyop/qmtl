# Checking first results against run records

A first attempt can wait for input. [Read the sequences and receipt times across two markets](summary_observations.md) to distinguish it from the first valid decision.

[Reading a first result](../contracts/strategy_authoring.md) · [Independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/first_result.json) · [M28 #2208](https://github.com/hyophyop/qmtl/issues/2208)

## When did the strategy have enough information?

The previous summary missed the first valid target on a finalized bar. It also suggested supplying missing data and submitting another evaluation while a cancellation was pending. These observations match `run.summary()` to rows from `run.result()` for the same run.

| Recording | Valid decisions / attempts | First valid decision | First input hold | First command hold |
| --- | --- | --- | --- | --- |
| day1 | 5 / 5 | Row 1, X 41, empty bid set | None | None |
| gap | 0 / 5 | None | Row 1, bar ending at −1,740,000ms | None |
| gap world review | 0 / 0 | None | Same bar during history preparation | None |
| Final bar and correction | 3 / 3 | Row 2, target 8 | None | Row 2, no quote |
| Signal | 2 / 4 | Row 3, X 42, empty bid set | Row 1, signal | None |
| Two markets through row 1 / 4 / 5 | 0 / 1, 3 / 4, 3 / 5 | None, keep on Y 101 at row 2, same | Preparing at row 1, none, misalignment at row 5 | None |
| Optional / required / optional without history | 7 / 7, 5 / 7, 7 / 7 | Row 1, X 41, empty bid set for all three | None, bar ending at 60,000ms at row 3, none | Pending cancellation at row 5 / 10, none |
| Fill and expiry / automatic expiry | 8 / 8, 5 / 5 | Row 1, X 41, empty bid set in both | None | Pending cancellation at row 12, none |

The bar example skips unconfirmed row 1 and duplicate row 3. The correction at row 4 produces a new decision. In the fill case, row 13 confirms the cancellation pending at row 12. Automatic expiry counts the withdrawal inserted at 110ms on row 7 once. Superseded timers and duplicate fills add no decisions.

## Reading and recovering

Pass one existing request to the `compare_recordings` example in either language for its summary. Two requests return [the first differences](trace_comparison.md). Each request must be readable by the current subject in `paper`.

The installed synchronous and asynchronous Python and Rust paths each read ten evaluations. We stopped a simulation after its first command. The same four paths read it after the stop, after the service restart and after explicit resumption for 52 reads in total. The two original rows remained unchanged through the restart and the run then reached 13 rows and four simulated commands. Reads added no commands or fills. Revocation blocked a fresh read while the earlier summary remained available. Both clients rejected inconsistent rows, quantities, reasons and incomplete extensions. Reports with none of the four extension fields continue to use the earlier format.

We copied the public examples into clean installation directories and varied the check order. The permission test initially assumed exactly one request store and encountered another project's references. Limiting it to the newly created store passed in both orders and preserved permissions on the existing directory.

## Cost and reproduction

The `p28final` file in the [measurements](https://github.com/hyophyop/qmtl/tree/next/verification/m28-first-result) compares the previous and final summaries. We fixed the receipt and progress of each local evaluation on macOS 26.5.2 arm64 with Python 3.11.18. Each revision ran in four order-balanced batches of 512 after 32 warm-ups per batch. The 2,048 pairs include projection, JSON encoding and parsing of the receipt, progress and summary, SDK validation, reading the summary and flushing the log. The response size covers those three objects. It excludes grants, HTTP, storage reads, external transport and Rust timings. Other local checks ran concurrently.

| Input | Response B | Summary B | p50 / p95 / p99 (µs) | Max (µs) | Total (ms) |
| --- | --- | --- | --- | --- | --- |
| closed | 4893→5153 | 549→809 | 115.7 / 169.2 / 395.4 → 149.3 / 190.6 / 461.6 | 16728.8→29741.5 | 308.2→389.3 |
| required | 10734→11107 | 565→938 | 243.9 / 288.3 / 499.8 → 293.0 / 378.5 / 647.2 | 6408.8→23076.0 | 542.8→665.9 |
| window | 67497→67792 | 565→860 | 1431.4 / 1695.9 / 5533.4 → 1493.5 / 1771.8 / 5622.3 | 13268.8→8363.9 | 3181.7→3300.3 |

`closed` has 5 rows, `required` has 11 and `window` has 96. The summary tracks the two ends of the interval without storing all timestamps. Projection alone on 96 rows went from 35.500 to 28.333µs at p50. The additional evidence and checks raised total cost in all three cases.

`p28init` is the first version with the extension and validation. We then removed two serialization passes while retaining exact types. In the same before-to-after direction across `p28typed` and the reversed `p28reverse`, five-row p50 went from 151.5 to 143.7µs and 150.9 to 148.1µs. Eleven-row p50 went from 290.1 to 281.3µs and 292.0 to 289.8µs. At 96 rows the direction changed, from 1.431 to 1.454ms and 1.481 to 1.473ms. Five-row p99 rose from 301.9 to 648.0µs on the second run. Response sizes were identical for the two revisions.

```sh
initial=f51cc18df68753cd9992bd2fbd587e77c89fa544
checked=4be8ccf5ef1133b8a2e43145417a8be12988c5b4
typed=1a1d0623948c7bf8ce3c663ab400b623eca81a59
final=6665f08145f5d5d31e7aecd2cf55cda156340ae7
cabal build exe:qmtl-kernel
bash scripts/compare_first_result.sh "$initial^" "$checked"
bash scripts/compare_first_result.sh "$checked" "$typed"
bash scripts/compare_first_result.sh "$typed" "$checked"
bash scripts/compare_first_result.sh "$initial^" "$final"
```
