# Reusing closed-bar targets and two-market changes

Two authors followed the [examples](../contracts/strategy_authoring.md) to reconnect the same declaration and add a new condition. The [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/event_outputs.json) distinguish inputs to the new decision from those needed by the earlier expression.

## Which event changed first

- **Target quantity** became three lots at a confirmed close of ten ticks or more. Other closes used the previous expression. With bars alone the first difference was row five. With a quote and one lot in inventory, row three requested two lots in O8 to reach three. The duplicate revision was skipped. A correction reduced the target to zero at row five and prompted C9. Two lots remained reserved pending confirmation of cancellation.
- **Partial change** added `X.ask` to `X.bid` and `Y.ask`. The new branch applied only at an ask difference of at least two ticks. When X arrived first at a tied timestamp with a 51ms lifetime, O8 appeared at row three. With a 50ms lifetime row three held on alignment. With Y first it kept the order intent unchanged. Both variants first ordered at row four. The working order survived the keep at row six and alignment hold at row seven.
- An initial bid of four ticks at both observations made the two receive orders give the same result. Changing only the initial bid to five ticks exposed the difference. An offline test using `Z` and `A` as market names preserved the first market's role.
- In the first installation test Rust rejected the foreign reads `Z.close` and `Z.ask` at `markets`. Event checks now identify the offending read. Alignment checks on managed buy rules remain in place. Both SDKs matched the error and location in twelve refusals each.

## Resuming in the other language

The `installed` entry in the [records](https://github.com/hyophyop/qmtl/tree/next/verification/m36-event-outputs) covers both directions. Reconnecting the unchanged output reproduced the expanded declaration. We compared evaluation and simulation of the edited rule. The executor was stopped at row three after recording the first command. We resumed through the other SDK and checked the same receipt, prefix and final result from both languages. Each of two target runs had five rows and two simulated commands. Both two-market runs had seven rows and one command each. We checked the previous declaration and evaluation again. External measurements and live orders were omitted.

## Editing and replay cost

`paired` contains two rounds on macOS arm64, Python 3.11.18 and optimized Rust 1.100.1. Each measurement alternated order after twelve warm-up pairs. Round two started in the opposite order. Initial one-minute load averages ranged from 48.2 to 51.7. Adding the new branch changed the target JSON from 198 to 261B and the two-market JSON from 336 to 501B. Initial and final implementations produced the same declarations for each test below.

Python added the condition. Rust reconnected the existing expression on the edited declaration. Both measured 4,096 pairs after import through export, size logging and flush. Rust timings exclude interprocess transfer. Python avoids rechecking parsed ports and Rust borrows the declaration to copy just the requested expression. The figures show initial → final implementation. Totals are in ms and other times in µs.

| Round | Rule | Language | p50 | p95 | p99 | Maximum | Total |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | target | Python | 21.208→20.667 | 27.083→28.333 | 117.959→99.917 | 60315.750→69496.000 | 370.848→406.396 |
| 1 | target | Rust | 14.375→13.375 | 88.417→80.625 | 199.541→196.333 | 1534.875→19403.917 | 117.856→135.803 |
| 1 | pair | Python | 33.916→32.333 | 112.750→108.042 | 242.458→270.791 | 142982.167→118188.042 | 519.660→580.241 |
| 1 | pair | Rust | 17.208→15.500 | 55.625→52.625 | 113.125→124.875 | 4127.875→2585.459 | 104.150→103.580 |
| 2 | target | Python | 21.250→20.708 | 39.917→39.750 | 162.083→130.125 | 81908.750→185743.500 | 207.441→540.533 |
| 2 | target | Rust | 13.333→12.417 | 45.000→42.833 | 112.334→115.000 | 1203.542→3850.959 | 82.555→89.767 |
| 2 | pair | Python | 33.959→32.417 | 126.208→117.667 | 510.167→314.917 | 157615.334→184593.750 | 1193.203→675.676 |
| 2 | pair | Rust | 19.292→17.250 | 89.583→87.625 | 224.958→212.708 | 2424.041→3168.875 | 134.874→129.849 |

Medians fell in every case. Two-market p99 rose for both languages in round one. Rust target p99 rose in round two. The target total rose in all four comparisons.

With the same edited declarations, 512 pairs compared reference and incremental replay in the core. Every pair agreed. Times cover one kernel call through logging and flush. Entries are reference / incremental. Requests and responses are B per call, times are ms. This table compares the two replay modes.

| Round | Rule | Request | Response | p50 | p95 | p99 | Maximum | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | target | 892 / 894 | 2381 / 2381 | 0.273 / 0.270 | 0.839 / 1.019 | 4.108 / 2.681 | 64.242 / 88.478 | 274.828 / 391.544 |
| 1 | pair | 1347 / 1349 | 4130 / 4130 | 0.466 / 0.451 | 2.294 / 2.494 | 28.516 / 6.394 | 62.471 / 93.360 | 659.436 / 625.648 |
| 2 | target | 892 / 894 | 2381 / 2381 | 0.265 / 0.272 | 1.975 / 1.549 | 13.375 / 12.912 | 145.554 / 316.791 | 565.683 / 729.882 |
| 2 | pair | 1347 / 1349 | 4130 / 4130 | 0.579 / 0.546 | 3.636 / 3.245 | 43.814 / 31.682 | 126.864 / 115.195 | 1039.629 / 959.968 |

## Repeat measurements from published commits

Run observation and journal checks for reapproval were added during integration after the initial timings. The strategy editing sources in the two SDKs were unchanged. For the [second comparison](https://github.com/hyophyop/qmtl/blob/next/verification/m36-event-outputs/rebuilt.jsonl) we rebuilt `0a319fb5` and `6c29e736` from the reproduction steps below in separate directories. We used the same sample counts, ordering and logging costs. One-minute load averages were 23.3–23.9. Declaration sizes and both replay modes' request and response sizes were unchanged from the previous comparison. Reference and incremental replay matched on every pair.

All eight edit p50 values, six p99 values and seven totals fell. Two-market p99 rose in Rust in the first round and in Python in the second. Target totals fell in three of four comparisons and rose from 81.038 to 100.418ms in the first Rust round. Load and builds differed across experiments, so we cannot generalize a reduction in total time.

## Reproduction

```sh
first=0a319fb5b79533d07638b8bccd3b087f9ac2ef40
diagnosis=d5582b728d7ef8a3a7dadab374ac1f4270c883d2
checked=6c29e7367846e0e4041bed9ca486b1c098011d1a
git diff "$first" "$diagnosis" -- rust/qmtl-sdk/src
tmp=$(mktemp -d)
git worktree add --detach "$tmp/checked" "$checked"
cd "$tmp/checked"
bash scripts/check_install.sh
cabal build exe:qmtl-kernel
git archive "$first" python/qmtl | tar -x -C "$tmp"
for version in "$first" "$checked"
do
  tree="$tmp/$version"
  mkdir -p "$tree"
  git archive "$version" rust/qmtl-sdk | tar -x -C "$tree"
  cp scripts/event_output_cost.rs "$tree/rust/qmtl-sdk/examples/"
  cargo build --release --locked --manifest-path "$tree/rust/qmtl-sdk/Cargo.toml" \
      --target-dir "$tree/build" --example event_output_cost
  cp "$tree/build/release/examples/event_output_cost" "$tree/measure"
done
export PYTHONPATH="$PWD/python"
for order in '' '--reverse'
do
  uv run --locked python -m scripts.event_output_probe "$(cabal list-bin exe:qmtl-kernel)" \
      "$tmp/python/qmtl" "$tmp/$first/measure" "$tmp/$checked/measure" $order
done
```
