# Rebinding market roles in both SDKs

We used `markets()` and `with_markets()` from the [authoring examples](../contracts/strategy_authoring.md) with [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_roles.json). The edit fixes the roles first and then derives ports in name order. For primary Z and peer A, A comes first in the read list and Z still owns the order.

## Names and roles

| Case | First simulated command | Subsequent observations |
| --- | --- | --- |
| Rename X to Y in the closing target and recording | Row 3, buy 2 lots on Y | Both lots stayed reserved after the correction and cancellation request at row 5. |
| Swap the two names in both strategy and recording | Row 3, buy 1 lot on Y | Row 6 kept the order and row 7 held for alignment. |
| Swap only the roles on the same tape | Row 2, buy 1 lot on Y | Ask 8 on X and bid 4 on Y were four ticks apart. With the original roles, ask 7 on Y and bid 5 on X were two ticks apart and the rule kept the previous state. Both held for alignment at row 7. |
| Rename X to Z in the stateful strategy and tape | Row 2, buy 2 lots on Z | Cancellation at row 3, another order at row 10 and cancellation at row 11. Previous values and state versions matched on all 13 rows including fills and timers. |

The changes are simultaneous. Renaming X to Y and then replacing Y in the result would merge the two roles. Seven declarations crossed in both directions, including state named `X` and `read`, the `buy` slot, shared registered calls, a handler and closed minutes. Reconnecting the original markets restored the original declaration on all 14 round trips. Both clients rejected 28 edits before submission for role count, collisions, identifiers and post-hoc labels.

In the initial Python counterexample, four template expansions reading market `label` exported successfully and then failed on import. Construction now reports the same `noncausal_input` and location as import. A constant rule with no reads retains its primary market.

## Resumption and recording

In the [installed run records](https://github.com/hyophyop/qmtl/tree/next/verification/m37-market-roles), `installed` covers all four cases in both directions. Each change produced a different graph. We interrupted the runner at the first recorded simulated command and resumed from the other SDK. All eight recoveries preserved the receipt and preceding rows. Final rows and simulated orders matched evaluation. Reopening the original run also returned the original result. We omitted external orders and venue measurements.

## Editing cost

On macOS arm64, Python 3.11.18 and optimized Rust 1.100.1, we warmed up with 12 pairs, then alternated the order of 4,096 pairs per case. Round 2 started in the opposite order. Timing covered role inspection and replacement on an imported declaration through export, size logging and flush. Rust interprocess transfer and result checks in both languages were outside the interval. Equal-length names kept declaration sizes at 261B for target, 501B for pair and 886B for state.

In `interim`, we reused constants and previous-state leaves and copied just the decision and triggers for Rust edits. At one-minute load averages of 120.0–122.5, Python state p99 rose in both rounds. The final version changes each distinct read once per declaration and removes repeated input checks. Rust is unchanged from the intermediate version.

In `paired`, one-minute load averages ranged from 163.0 to 185.4. Below, initial→final totals are in ms and other times in µs. Across 12 comparisons p50 fell in all 12, p99 in eight and totals in seven. Some intervals still showed long delays. Load differed between series, so these measurements cannot isolate the effect of a single edit.

| Round | Rule | Language | p50 | p95 | p99 | Max | Total |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | target | Python | 30.166→24.250 | 36.583→29.583 | 102.625→47.250 | 307775.625→740.459 | 615.891→105.650 |
| 1 | target | Rust | 12.916→12.208 | 66.000→60.834 | 219.791→184.833 | 4956.291→3968.083 | 132.421→122.844 |
| 1 | pair | Python | 49.500→41.709 | 56.625→47.458 | 283.292→212.375 | 216142.250→176525.875 | 522.291→1124.950 |
| 1 | pair | Rust | 39.250→36.000 | 127.500→110.666 | 1007.542→1252.250 | 10992.625→14214.375 | 324.370→337.052 |
| 1 | amount | Python | 78.417→59.417 | 147.625→75.209 | 535.000→532.292 | 106614.250→132967.125 | 920.166→1059.160 |
| 1 | amount | Rust | 54.083→51.250 | 157.875→172.584 | 1174.000→1498.709 | 9614.458→6171.792 | 371.020→382.374 |
| 2 | target | Python | 30.292→24.250 | 35.958→28.542 | 120.209→94.250 | 108935.125→114467.459 | 678.128→442.655 |
| 2 | target | Rust | 32.208→30.334 | 93.333→86.416 | 695.250→974.625 | 6164.041→7497.750 | 244.636→249.363 |
| 2 | pair | Python | 50.042→42.000 | 68.167→58.542 | 590.500→938.708 | 251326.417→117274.416 | 1471.369→869.027 |
| 2 | pair | Rust | 20.375→18.167 | 100.083→93.875 | 611.750→313.458 | 6184.875→10312.125 | 248.481→197.629 |
| 2 | amount | Python | 79.250→59.875 | 165.666→95.917 | 1351.291→577.917 | 130149.417→96732.000 | 1351.499→802.866 |
| 2 | amount | Rust | 47.166→43.916 | 173.667→158.333 | 1451.542→1098.000 | 10910.875→9757.167 | 404.147→341.438 |

Reference / incremental replay ran 512 pairs per edited declaration. The paired rule used the same tape with only the roles swapped. Timings include kernel requests, responses, instrumentation and logging. All results matched within pairs. Times are in ms.

| Round | Rule | Request B | Response B | p50 | p95 | p99 | Max | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | target | 892 / 894 | 2381 / 2381 | 0.672 / 0.692 | 5.254 / 4.858 | 10.419 / 16.794 | 54.044 / 71.563 | 730.588 / 770.606 |
| 1 | pair | 1347 / 1349 | 4224 / 4224 | 1.028 / 1.037 | 6.348 / 5.275 | 18.056 / 31.827 | 136.230 / 68.248 | 1110.253 / 1116.987 |
| 1 | amount | 2061 / 2063 | 7181 / 7181 | 1.435 / 1.512 | 14.722 / 12.934 | 49.231 / 60.791 | 120.773 / 113.506 | 1923.827 / 2137.630 |
| 2 | target | 892 / 894 | 2381 / 2381 | 0.902 / 0.892 | 4.605 / 4.362 | 25.210 / 18.393 | 101.196 / 115.502 | 949.225 / 1034.827 |
| 2 | pair | 1347 / 1349 | 4224 / 4224 | 1.071 / 1.117 | 7.277 / 7.229 | 36.817 / 26.555 | 120.501 / 85.910 | 1275.076 / 1230.812 |
| 2 | amount | 2061 / 2063 | 7181 / 7181 | 1.641 / 1.623 | 15.725 / 12.814 | 47.882 / 59.433 | 128.111 / 92.477 | 1939.975 / 2102.756 |

## Repeat measurements from published commits

The run observation and reapproval journal checks were integrated after the first comparison. Strategy editing sources stayed the same. Following the reproduction steps below, we rebuilt the two Rust programs from `e57e8847` and `65c15fd6` in separate directories and compared `e57e8847` and `27c355cb` in Python. In the [repeated comparison of the final implementation](https://github.com/hyophyop/qmtl/blob/next/verification/m37-market-roles/rebuilt.jsonl), one-minute load averages were 25.7–25.8. Strategy sizes and request and response sizes in each replay mode matched the earlier measurement. Every replay pair yielded equal outputs.

With the same sample counts and logging costs, p50 and total time fell in all twelve edit comparisons. The p99 fell in ten and rose in both Rust target rounds (98.833 to 102.625µs and 35.750 to 36.000µs). We kept these observations separate from the previous measurements under different load.

We checked market name boundaries separately at `77b1cd6b`. For each `name` in the [inputs and results](https://github.com/hyophyop/qmtl/blob/next/verification/m37-market-roles/role-names.jsonl), build the input with `scripts.market_role_cases.source(name)`. We passed each entry in `restored` to Python's `with_markets` and the Rust example `event_rules - markets input_file primary peer`, using `-` for an absent peer. Both declarations matched in 154 cases including 80 characters, shared prefixes and operation names. Restoring the original roles on the other language's output recovered the original. The last two values in each `rejected` entry are the error code and location. Both languages rejected the same 42 cases at matching locations, including 81 characters, forbidden characters and future labels. These checks edited declarations locally.

## Reproduction

```sh
first=e57e884768fa2fc2b68021e4b216f38362e81bf8
trial=9af73b05177f14234145929472b8edafb0594366
interim=65c15fd656c0e043e90cb6a7f7f826f79b988b8e
checked=27c355cb4c46fe66d23c2a2b2f506811e57d01b1
git show "${trial}:scripts/market_role_checks.py"
tmp=$(mktemp -d)
git archive "$first" python/qmtl | tar -x -C "$tmp"
for version in "$first" "$interim"
do
  tree="$tmp/$version"
  mkdir -p "$tree"
  git archive "$version" rust/qmtl-sdk | tar -x -C "$tree"
  git show "${trial}:scripts/market_role_cost.rs" > "$tree/rust/qmtl-sdk/examples/market_role_cost.rs"
  cargo build --release --locked --manifest-path "$tree/rust/qmtl-sdk/Cargo.toml" \
      --target-dir "$tree/build" --example market_role_cost
  cp "$tree/build/release/examples/market_role_cost" "$tree/measure"
done
git diff --exit-code "$interim" "$checked" -- rust/qmtl-sdk
for version in "$interim" "$checked"
do
  git worktree add --detach "$tmp/run-$version" "$version"
  (
    cd "$tmp/run-$version"
    cabal build exe:qmtl-kernel
    export PYTHONPATH="$PWD/python"
    for order in '' '--reverse'
    do
      uv run --locked python -m scripts.market_role_probe "$(cabal list-bin exe:qmtl-kernel)" \
          "$tmp/python/qmtl" "$tmp/$first/measure" "$tmp/$interim/measure" $order
    done
    if [ "$version" = "$checked" ]; then bash scripts/check_install.sh; fi
  )
done
```
