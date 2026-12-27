# Editing private state and outputs in a saved strategy

Exchange the `bar_age` declaration between [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/event_rules.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/event_rules.rs) and run `edit_state` to revise [private state and the buy expression](../contracts/strategy_authoring.md). The source stores whether the [two-bar range](bar_age.md) is at most eight ticks in `previous`. Both the previous value and the current condition must hold to bid.

## First decision change on the same 15 rows

The [independent input and expected results](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/state_edit.json) give quotes 46 and 50 a two-tick spread and all others three ticks. `armed` takes the conjunction of the incoming `previous` and the current range condition. Output reads the state from before the event, regardless of pending writes.

| Change | First row differing from source | Quotes with buy intent | Rows of simulated new O8 · cancel request C9 |
| --- | --- | --- | --- |
| Source | — | 42, 47–51 | 2 · 7 |
| Only add `armed` | None | 42, 47–51 | 2 · 7 |
| Only add a three-tick test to `previous` | 11 | 42, 48–50 | 2 · 7 |
| Both edits, then select the original output only when `armed` | 2 | 49, 50 | 13 · 15 |

Row 2 first writes true to `armed` while the output stays empty. Unavailable input, an unconfirmed bar and events outside the trigger preserve the version on rows 3–6, as does the duplicate on row 8. Quote 46 on row 10 leaves `previous` false despite an eight-tick range because its spread is too narrow. Two more confirmations precede the bid on row 13. The spread narrows again on row 14 and withdrawal follows on row 15. The source's later buy intents after C9 produce no new order. There are no cancel confirmations or fills.

Restoring the initial value, assignment and original full output recovered the same receipt in both languages. Six changed declarations using the original key and eight invalid files were rejected. Each SDK checked 15 refusal sites for state, authority, unit, market and output kind. Removing the output reads from a 60-bar template and keeping only a seven-bar assignment reduced history to seven. Replacing that assignment with an inventory check reduced it to zero.

The [installed checks](https://github.com/hyophyop/qmtl/blob/next/scripts/state_edit_checks.py) matched all 15 rows across both authoring directions and local and worker placements. We stopped after the first decision on row 1 and the first simulated command on row 13. All four cross-language recoveries preserved 15 rows and two simulated commands. The original request was checked again at the end.

## Authoring costs and reproduction

In the [comparison data](https://github.com/hyophyop/qmtl/tree/next/verification/m24-state-edit), `first` compares the initial implementation with fewer scans of constant assignments in Python and fewer copies of whole declarations in Rust. `final` includes consolidation of the shared edit boundary and recovery checks. `confirm` repeats that comparison. The runs used macOS 26.5.2 arm64, Python 3.11.18 and Rust 1.100.1 locally.

| Run | p50 / p95 / p99 (µs) | Maximum (ms) | Total (ms) |
| --- | --- | --- | --- |
| first · Python | 347.9 / 379.0 / 468.0 → 306.0 / 334.7 / 436.5 | 2.594 → 4.598 | 2877.6 → 2543.5 |
| first · Rust | 93.6 / 100.5 / 117.0 → 81.5 / 85.8 / 101.6 | 0.200 → 0.202 | 775.6 → 669.3 |
| final · Python | 355.2 / 411.1 / 504.7 → 308.3 / 362.4 / 494.6 | 5.878 → 27.043 | 2977.7 → 2694.7 |
| final · Rust | 96.0 / 102.6 / 138.5 → 81.5 / 85.9 / 103.0 | 5.792 → 4.640 | 826.6 → 675.1 |
| confirm · Python | 354.6 / 385.0 / 501.8 → 309.6 / 334.4 / 476.5 | 4.529 → 6.229 | 2948.3 → 2593.6 |
| confirm · Rust | 95.9 / 100.4 / 122.0 → 81.5 / 85.2 / 97.7 | 1.048 → 0.323 | 796.9 → 671.0 |

Each iteration reads declarations with one and 31 states, adds and replaces a write, and changes the output. Timings include checking the exported declarations and flushing the log. Input and output sizes were 433→706B and 1,273→1,546B on both revisions. Four blocks of 2,048 iterations after 64 warmups each gave 32,423,936B per language and revision. All three comparisons reduced p99 and total time. Python maxima rose in all three. The `final` run overlapped with installation builds. These checks establish no network or live latency or deadline result. No live orders or external measurements were made.

```sh
for candidate in 3b6118cf4d5f0e7e3eddc0d8489215a61dabdb70 c7962d3b70ddbb0b33ab2781518bb8bf9d997a4c c7962d3b70ddbb0b33ab2781518bb8bf9d997a4c
do
  bash scripts/compare_event_edits.sh 6944b425177273b071579239561787f3d87e5052 "$candidate" state
done
```
