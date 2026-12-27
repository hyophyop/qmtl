# Selecting finalized bars within an explicit age limit

The `bar_age` examples in [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/event_rules.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/event_rules.rs) require two consecutive observations of a two-minute range of at most eight ticks. The [anchor age limit](../architecture/sdk.md) is 62,000ms. The required-close policy and a 61,999ms control use the same [inputs and independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/bar_age.json).

## First difference in decisions

| Applied (ms) | Quote | End · revision | Age (ms) | Range (ticks) | Decision | State version |
| --- | --- | --- | --- | --- | --- | --- |
| 61,999 | 41 | 0 · 1 | 61,999 | 8 | Empty | 1 |
| 62,000 | 42 | 0 · 1 | 62,000 | 8 | Bid, new request O8 | 2 |
| 62,001 | 43 | 0 · 1 excluded | 62,001 | — | Unavailable | 2 |
| 65,000 | 44 | 0 · 1 excluded | 65,000 | — | Unavailable | 2 |
| 65,000 | 45 | 60,000 · 1 | 5,000 | 10 | Empty, cancel request C9 | 3 |
| 66,000 | 46 | 60,000 · 2 | 6,000 | 8 | Empty | 4 |
| 66,001 | 47 | 60,000 · 2 | 6,001 | 8 | Bid, cancellation pending | 5 |

The default policy first blocks at 41 and the 61,999ms policy at 42. Both controls first request a simulated order at 47. The finalized bar is applied between 44 and 45. A provisional update, finalization, revision and duplicate 45 bring the row count to 11. Rows without evaluation omit `bar_windows`. There are no fills.

[Preparation and replay tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_bar_age.py) reproduced a review at 62,000ms with only close 0. The first implementation omitted the new expression’s history during preparation. After the fix, fallback reports a missing −60,000ms and the required-close policy a missing 60,000ms. Using both reports both closes. Supplying 60,000ms moves both windows to 0 and 60,000ms. Revisions invalidate ranges, and unselected branches leave no evidence.

[Both installations](https://github.com/hyophyop/qmtl/blob/next/scripts/bar_age_checks.py) retained the limit when the other language changed the window to one bar. The first range changed from 8 to 7 ticks. Four request conflicts and 18 invalid declarations were refused. Local and worker evaluations agreed with simulation. Resuming after the first decision or first command in both directions recovered all 11 rows and two simulated commands in all four trials.

## Local replay cost

In the [raw results](https://github.com/hyophyop/qmtl/tree/next/verification/m23-bar-age), `first` uses A (`12082621f257c750a2170dd9c8a8d6da720cfd3a`), `second` uses B (`011087ed590a6571bbc57cc8d0df4f5855722e85`), and `final` and `confirm` use C (`58bcb3b04afd246cb5b47feeb57d0ada5033a3d9`). The 96-quote `legacy` scenario compares each build with the previous milestone. The 11-row `bar-age` and 512-bar, 96-quote `long-window` scenarios compare reference with incremental evaluation in A, then A with each subsequent incremental build. In A, incremental evaluation recomputed the long range each time. Its p99 rose from 21.457 to 23.683ms. B reuses the range until a bar changes or the minute ends, checking age on every event. C uses one selector for preparation and execution.

|  | p50 / p95 / p99 (ms) | MAX (ms) | Σ (ms) |
| --- | --- | --- | --- |
| final · legacy | 2.910 / 3.906 / 5.969 → 2.915 / 3.781 / 6.275 | 15.379 → 14.575 | 1,568.0 → 1,563.9 |
| final · bar-age | 0.393 / 0.537 / 0.582 → 0.391 / 0.540 / 0.579 | 1.722 → 1.731 | 210.7 → 209.0 |
| final · long-window | 17.932 / 19.140 / 20.729 → 5.880 / 6.511 / 8.834 | 21.955 → 11.061 | 9,227.5 → 3,008.1 |
| confirm · legacy | 2.988 / 5.779 / 9.230 → 2.993 / 5.695 / 8.208 | 33.213 → 13.407 | 3,421.6 → 3,387.2 |
| confirm · bar-age | 0.526 / 2.616 / 10.504 → 0.521 / 2.201 / 8.672 | 25.677 → 47.965 | 996.3 → 929.3 |
| confirm · long-window | 18.852 / 22.937 / 28.669 → 6.265 / 9.224 / 13.150 | 65.806 → 21.135 | 19,903.9 → 6,721.2 |

The long window improved in both trials. The p99 change varied on the legacy path. Both short runs had lower p99 but higher maxima. Duplicate 45 occurred at 65,000ms and was received and applied at 65,001ms. The 11-row and installation trials were rerun after correcting an initial test input that used the occurrence time for receipt. All responses agreed in the two final comparisons. Request and reply sizes remained 13,985 and 44,321B, 1,934 and 6,482B, and 50,673 and 64,531B, respectively. The interval includes kernel pipes, result comparison and a temporary log flush. Local CI overlapped these trials. Exchange and Tokyo measurements and live orders were omitted. Strategy deadlines remain unassessed.

## Reproduction

On macOS 26.5.2 arm64 with Python 3.11.18, build each revision with `cabal build exe:qmtl-kernel`. Set `M22_KERNEL` and `A_KERNEL` to the previous milestone and A binaries. After an equality check and seven warm-ups per arm, alternate execution order. `confirm` uses 1,024 pairs and the others 512. Omit `--before` for the two new scenarios on A.

```sh
export PYTHONPATH=python
kernel="$(cabal list-bin exe:qmtl-kernel)"
for n in 512 1024
do
  uv run --locked python -m scripts.composition_probe "$kernel" --before "$M22_KERNEL" --pairs "$n"
  for run in --bar-age --long-window
  do
    uv run --locked python -m scripts.composition_probe "$kernel" "$run" --before "$A_KERNEL" --pairs "$n"
  done
done
```
