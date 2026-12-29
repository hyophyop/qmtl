# Checking every recorded row and its private state

In [M43 · #2239](https://github.com/hyophyop/qmtl/issues/2239), we replaced a later bid size in [evaluation and simulation results](../contracts/strategy_authoring.md#observed-run-rows) with a negative value. The first decision and the [command journal](run_commands.md) stayed intact. Both earlier readers accepted the three changes. Both now return `invalid_response` even on row 95 without a command. The original receipt still works.

## Where the observations differ

The [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_rows.json) use ticks for prices and lots for sizes. Rows start at one. Each command in the table belongs to the indicated row.

| Recording | Length | Row | Incoming quote | Bid market · price × size | Command |
| --- | ---: | ---: | --- | --- | --- |
| amount | 13 | 10 | X 44 | X · 4 × 2 | O10 |
| pair | 10 | 8 | Y 503 | X · 5 × 1 | O10 |
| window | 96 | 95 | X 135 | X · 4 × 1 | None |

- `amount` retains version 3 on the duplicate fill at row 4. Changing the previous price at the same version or changing a size to a price at row 10 fails.
- `pair` decides on X using a quote for Y. The strategy has no private state. The different markets on the event and the order are valid.
- `window` uses 512 closed bars and 96 quotes. It decides at row 95 with a bar age of 62,000 ms. Row 96 at 62,001 ms keeps version 95. Checks include the units on this last row.

## Rejection and recovery

The `restored-*` files in the [verification data](https://github.com/hyophyop/qmtl/tree/next/verification/m43-run-rows) cover single edits to copies of six local runs. A read-only test server supplied the responses after the project closed. **Each** synchronous and asynchronous Python and Rust reader made 84 lookups. Including the health check, the request and response bodies totaled 4,719 B and 1,762,299 B.

| 30 edits × two actions | Accepted | invalid_input | invalid_response |
| --- | ---: | ---: | ---: |
| Earlier Python | 54 | 2 | 4 |
| Earlier Rust | 54 | 0 | 6 |
| Each updated SDK | 0 | 0 | 60 |

Python had classified the floating-point lot value `1.0` in a reply as an input error twice. Malformed replies now yield a response error. An input error reported in a well-formed server reply retains its code. We also fixed a regression in the first Rust implementation that rejected `null` on a side without private state in a comparison.

The installed readers in `installed.jsonl` made 150 lookups each. Each reopened six original runs and read six empty prefixes, six partial prefixes and six older summaries without first decision details. They rejected 108 contradictions across complete, partial and older formats. Twelve more refusals on reopen and while waiting for completion preceded six successful recoveries. Bodies including health totaled 8,415 B and 3,232,542 B. Reads submitted, resumed and traded nothing.

## Validation cost and traffic

We paired reads of the same local results on macOS arm64 (Darwin 25.5.0) with Python 3.11.18 and Rust release binaries. Each phase alternated order and excluded 12 warmup pairs. Timings include the run ID check and writing and flushing a temporary log.

- **Python validation** used 4,096 pairs with a fixed decoded response. **Python round trip** used 192 pairs on the same local paper runtime. **Rust** made 384 pairs of synchronous queries to a read-only peer serving a fixed response. The Python round trip and Rust include different amounts of server work.
- `amount` had four simulated commands. `pair` and `window` had three and one hypothetical commands respectively. `review` is a six-row control on a separate review path. The request body was 56 B each time. Responses were 10,703, 8,103, 67,915 and 11,422 B in order, unchanged from the earlier reader. Python round trips including HTTP headers totaled 11,110, 8,509, 68,322 and 11,829 B on one connection per read.
- `initial` covers the first implementation. `checked` and `repeat` cover the simplified one. Each file compares with the earlier reader in the same round. The `-r` suffix reverses the starting order. The table includes the long input in both repeat rounds and all other inputs in the second. Totals sum measured samples per phase.

| Path | Input | p50 ms | p99 ms | Total ms |
| --- | --- | ---: | ---: | ---: |
| Python validation · 1 | window | 0.0693 → 0.3002 | 1.4519 → 9.3544 | 751.36 → 3081.41 |
| Python validation · 2 | amount | 0.0601 → 0.0970 | 0.2826 → 0.4342 | 299.64 → 488.44 |
| Python validation · 2 | pair | 0.0423 → 0.0610 | 0.1362 → 0.1715 | 195.25 → 285.88 |
| Python validation · 2 | window | 0.0680 → 0.2960 | 0.2520 → 0.7495 | 321.54 → 1338.68 |
| Python validation · 2 | review | 0.0416 → 0.0413 | 0.1255 → 0.1264 | 184.35 → 185.87 |
| Python round trip · 1 | window | 15.4215 → 15.2718 | 111.4732 → 100.1194 | 4213.98 → 4065.00 |
| Python round trip · 2 | amount | 4.5357 → 4.8554 | 13.1433 → 13.8832 | 972.53 → 1000.18 |
| Python round trip · 2 | pair | 3.2579 → 3.1965 | 11.7493 → 11.7298 | 733.35 → 746.28 |
| Python round trip · 2 | window | 8.3882 → 8.5169 | 18.5714 → 16.9812 | 1762.27 → 1793.08 |
| Python round trip · 2 | review | 3.8273 → 3.7754 | 7.9842 → 7.6171 | 791.58 → 786.70 |
| Rust · 1 | window | 2.0275 → 2.0320 | 3.7959 → 4.2870 | 827.77 → 848.50 |
| Rust · 2 | amount | 0.6224 → 0.6222 | 2.0104 → 1.4708 | 260.76 → 251.38 |
| Rust · 2 | pair | 0.6118 → 0.6109 | 1.4138 → 1.5860 | 251.74 → 252.96 |
| Rust · 2 | window | 1.8256 → 1.8810 | 4.6577 → 2.8447 | 733.51 → 736.16 |
| Rust · 2 | review | 0.7468 → 0.7631 | 3.1003 → 1.9922 | 312.78 → 309.76 |

Python stopped copying decision fields on each row and shares the field checks. Recovery and run reads use the same checks for state names and units. Both implementations received 12,430 observations across 42 row shapes, including field removals, additions and boundary values. The sequence of decisions matched, including 648 acceptances of originals or changes the format permits (`sweep-*`). This covers the sampled inputs.

Median validation time for 96 rows rose from 0.0683 ms to 0.4235 ms in the first implementation. The simplified reader took 0.2960–0.3033 ms in four rounds. This cut about 28–30% from the first implementation and still cost more than the earlier reader. One-minute load averages ranged from 15.1 to 89.2 at sample starts. Validation p99 for this input rose in all four rounds and reached 32.2601 ms. The Python round trip and Rust showed both increases and decreases in p99 and totals. Other work shared the host, so code alone cannot explain the differences between rounds.

Checks cover the form of recorded rows and their state history within a single response. We did not rerun the strategy's decisions or verify fills, venue latency or real-time deadlines. [#2241](https://github.com/hyophyop/qmtl/issues/2241) covers the separate comparison path that only reports the first difference.

## Reproduction

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) in a checkout with full Git history. Check the four `run_rows` lines of `bash scripts/check_install.sh` and run `uv run --locked python -m pytest -q tests/scripts/test_run_row_evidence.py` against the archive. The commands below use the same earlier server and three separate SDK builds. Measurements stay in the printed temporary directory. Repeat the `checked` round for another sample.

```bash
set -eu
previous=c9de871237d5fe887999f338b13acb0c73fa840e
initial=58bf6347abdc0631d14c5a26600a1101615d3eb6
checked=99e6eb2667e53c4c992128826b9698424150865e
git diff --exit-code "$previous" "$initial^" -- python rust
tmp=$(mktemp -d)
printf '%s\n' "$tmp"
for rev in "$previous" "$initial" "$checked"
do
  mkdir "$tmp/$rev"
  git archive "$rev" | tar -xf - -C "$tmp/$rev"
done
(
  cd "$tmp/$previous"
  cabal build exe:qmtl-kernel
  uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels"
  uv venv --python 3.11 "$tmp/runtime"
  uv pip install --no-index --python "$tmp/runtime/bin/python" "$tmp"/wheels/*.whl
)
cd "$tmp/$checked"
for rev in "$previous" "$initial" "$checked"
do
  sdk="$tmp/$rev/rust/qmtl-sdk"
  cp scripts/run_command_cost.rs "$sdk/examples/"
  cargo build --release --locked --manifest-path "$sdk/Cargo.toml" \
    --target-dir "$tmp/build-$rev" --example run_command_cost --example verify_world
done
for rev in "$previous" "$checked"
do
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/run_row_replay.py \
    "$tmp/runtime/bin" --reader "$tmp/build-$rev/release/examples/verify_world" \
    >"$tmp/replay-$rev.jsonl"
  cat "$tmp/replay-$rev.jsonl"
done
for rev in "$initial" "$checked"
do
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/run_row_replay.py \
    "$tmp/runtime/bin" --sweep >"$tmp/sweep-$rev.jsonl"
done
cmp "$tmp/sweep-$initial.jsonl" "$tmp/sweep-$checked.jsonl"
cat "$tmp/sweep-$checked.jsonl"
for rev in "$initial" "$checked"
do
  for order in forward reverse
  do
    if [ "$order" = reverse ] && [ "$rev" = "$initial" ]; then continue; fi
    set --
    if [ "$order" = reverse ]; then set -- --reverse; fi
    (
      cd "$tmp/$rev"
      export PYTHONPATH="$PWD/python"
      uv run --locked python -m scripts.run_progress_probe --tools "$tmp/runtime/bin" \
        --before "$tmp/$previous/python/qmtl" --rows --groups 192 --replays 4096 "$@" \
        >"$tmp/python-$rev-$order.jsonl"
      uv run --locked python -m scripts.run_command_probe "$tmp/runtime/bin" \
        "$tmp/build-$previous/release/examples/run_command_cost" \
        "$tmp/build-$rev/release/examples/run_command_cost" --rows --groups 384 "$@" \
        >"$tmp/rust-$rev-$order.jsonl"
    )
  done
done
wc -l "$tmp"/*.jsonl
```
