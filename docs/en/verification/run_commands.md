# Checking per-row commands in evaluation and simulation

Read the [row and list contract](../contracts/strategy_authoring.md) alongside the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_commands.json). In one altered reply, row 2 of the size strategy requested two lots of X at four ticks with ID `O8`. Only the listed price changed to five ticks. Both prior readers accepted the matching count and first decision. Both SDKs now reject this reply with `invalid_response` at the session boundary.

## Evidence

- In `amount`, rows 2, 3, 10 and 11 of 13 emitted new, cancel, new and cancel requests. In `pair`, rows 2, 4 and 8 of 10 emitted new, amend and new requests. Amendments and cancellations can refer to the same target. Each command ID occurs once. See [size and state](amount_state.md) for outstanding size after a cancel request and the subsequent fills.
- Evaluation and simulation check each emitted command against the corresponding list in one pass. Prices and sizes must match in JSON type on both sides. One lot differs from a boolean true. Tests include 80-character names, both signed 64-bit price limits and the maximum unsigned 64-bit size. The [review and separate withdrawal](run_progress.md) ownership rules remain in force.
- In the [raw records](https://github.com/hyophyop/qmtl/tree/next/verification/m38-run-commands), `installed` covers the synchronous and asynchronous readers in the installed Python and Rust packages. A test server retained receipts and read grants from a local paper world. Each reader accepted 30 intermediate observations, including empty prefixes. It rejected 26 cases for each action, 52 in total, covering changes to contents and order, omissions, duplicate IDs and matching malformed commands. Initial reopen and targeted reconciliation waits each rejected four further replies.
- Four successful opens and four successful reads of the original result after rejection bring the total to 98 lookups per reader. With one health request, request and response bodies totalled 5,503B and 868,826B. No mutation or resume reached the test server and the clients created no request files. All four readers also passed the [restart and lost reply checks](accepted_run.md).
- Identical, valid changes on both sides require reconciliation with the original journal. Neither hypothetical nor simulated commands establish a real fill. External measurements and live orders were omitted.

## Reading the same execution

On macOS arm64, the order alternated within pairs and reversed at the start of round two. Each interval excluded 12 warm-up pairs. Times include checking the run ID, writing a log entry and flushing it. Arrows run from the earlier reader to the final build. Transfer sizes were identical across builds. The last column counts HTTP request and response bytes on a single Python connection. The two languages used different measurement paths, so these figures cannot rank them against each other.

| Input | Rows | Evidence | Request body B | Response body B | HTTP B |
| --- | --- | --- | --- | --- | --- |
| amount | 13 | 4 simulated commands | 56 | 10,703 | 11,110 |
| pair | 10 | 3 hypothetical commands | 56 | 8,103 | 8,509 |
| window | 96 | 1 hypothetical command | 56 | 67,915 | 68,322 |
| review | 6 | review control | 56 | 11,422 | 11,829 |

In `initial`, the first Python 3.11.18 implementation parsed both commands separately. Median validation for `amount` rose from 52.666µs to 59.083µs. The final version validates one command and checks field equality and numeric types on the other side. In the two `paired` rounds, the median increases were 4.124µs and 4.333µs. One-minute load averages ranged from 37.8 to 45.2. Some p99 and total times increased, with variation in the review control too.

### Python validation and handle creation

Each case used 4,096 pairs on the same decoded reply. Totals are in ms and other times in µs.

| Round | Input | p50 | p95 | p99 | Max | Total |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | amount | 51.667→55.791 | 81.375→92.375 | 293.542→335.208 | 69942.125→189842.958 | 550.778→860.273 |
| 1 | pair | 39.917→43.541 | 132.333→144.708 | 285.584→281.250 | 154467.917→86405.708 | 723.209→621.177 |
| 1 | window | 60.916→65.666 | 143.833→152.083 | 368.791→385.125 | 165383.958→116485.125 | 1034.217→888.010 |
| 1 | review | 41.208→41.042 | 48.667→48.958 | 223.667→191.250 | 87279.167→105650.334 | 627.560→587.095 |
| 2 | amount | 52.750→57.083 | 173.042→189.542 | 335.833→399.458 | 134440.000→169645.458 | 835.053→920.674 |
| 2 | pair | 39.750→43.375 | 144.500→158.458 | 311.542→335.500 | 150880.709→123822.625 | 557.142→1106.065 |
| 2 | window | 61.166→66.583 | 171.750→161.584 | 705.167→1525.750 | 93657.917→145435.625 | 761.637→1729.501 |
| 2 | review | 42.583→42.542 | 146.458→147.292 | 340.166→445.875 | 134930.083→104270.000 | 779.437→742.258 |

### Python reads from a local paper world

Each case used 192 pairs on an installed server. All times are in ms. The p99 fell in six of eight comparisons and total time fell in four.

| Round | Input | p50 | p95 | p99 | Max | Total |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | amount | 3.963→3.886 | 10.809→9.782 | 73.394→43.520 | 83.249→58.222 | 1129.736→993.106 |
| 1 | pair | 3.177→3.122 | 6.034→8.227 | 26.049→70.623 | 38.946→81.674 | 746.572→997.790 |
| 1 | window | 9.842→10.092 | 43.229→64.967 | 103.485→94.379 | 133.434→134.130 | 2679.021→3169.179 |
| 1 | review | 4.227→4.343 | 10.760→10.858 | 43.387→40.890 | 81.465→41.625 | 1129.425→1154.279 |
| 2 | amount | 3.609→3.408 | 7.817→7.159 | 69.558→47.313 | 69.978→51.944 | 1042.893→907.587 |
| 2 | pair | 2.737→2.723 | 5.826→5.350 | 37.071→45.947 | 115.696→55.877 | 774.786→764.369 |
| 2 | window | 9.665→9.963 | 54.124→55.931 | 110.985→91.405 | 130.443→106.654 | 2840.726→2837.437 |
| 2 | review | 11.118→11.987 | 36.662→38.240 | 74.888→67.152 | 90.411→82.298 | 2831.802→2834.556 |

### Rust reads of a fixed response

In `rust`, two release builds used the synchronous SDK to reread the same accepted run from a local HTTP test server for 384 pairs per case. All times are in ms. One-minute load averages were 90.7 to 93.7. The p99 fell in four of eight comparisons and total time fell in three. The first build produced identical executables in a shared build directory and was excluded. After building separately, the server increased only the first listed price by one tick in `amount` and `pair`. Timing normal reads started after the earlier reader accepted and the new reader rejected the altered reply.

| Round | Input | p50 | p95 | p99 | Max | Total |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | amount | 2.129→2.164 | 6.586→5.981 | 14.293→12.722 | 28.372→16.868 | 1068.145→1031.323 |
| 1 | pair | 1.302→1.348 | 4.357→4.959 | 12.513→13.414 | 35.250→28.416 | 711.068→731.511 |
| 1 | window | 5.706→5.743 | 13.185→13.169 | 24.635→20.809 | 39.225→27.517 | 2448.212→2454.939 |
| 1 | review | 2.159→2.168 | 7.127→7.277 | 13.568→12.698 | 36.213→37.528 | 1150.517→1119.764 |
| 2 | amount | 2.083→2.143 | 6.174→6.546 | 9.060→13.306 | 15.564→19.519 | 1003.306→1078.864 |
| 2 | pair | 1.837→1.836 | 5.108→5.690 | 9.806→10.797 | 14.699→21.891 | 849.650→899.087 |
| 2 | window | 5.496→5.444 | 12.806→12.955 | 26.934→19.988 | 34.349→33.873 | 2405.205→2359.438 |
| 2 | review | 2.082→1.997 | 5.580→6.285 | 10.626→11.327 | 25.442→19.012 | 996.993→1005.834 |

## Repeat measurements from published commits

Review journal checks were added after the initial verification. We used the published baseline, initial and final sources from the steps below and installed two Python servers in separate temporary environments. We also built the Rust readers in separate directories. For both amount and paired-market cases in both rounds, only the original reader accepted the one-tick difference. The final reader returned `invalid_response`. The [repeated observations](https://github.com/hyophyop/qmtl/tree/next/verification/m38-run-commands) in `rebuilt-initial`, `rebuilt-paired` and `rebuilt-rust` use the previous sample counts, starting orders and logging costs. Request and response body sizes matched the earlier measurements.

On the 13-row simulation, median validation and handle creation in Python increased from baseline by 5.999µs in the initial version and 4.333 and 4.250µs in the final version. One-minute load averages were 20.0–21.0 and 17.6–19.0 respectively. In eight comparisons of final versus baseline, Python round-trip p50 fell in seven, p99 in three and total time in three. For fixed Rust responses at loads of 16.6–17.6, p50 fell in four, p99 in six and total time in six. The two languages used different loads and response sources and cannot be ranked by these timings.

## Reproduction

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and use a checkout with full commit history.

```sh
set -eu
first=1a6d7c0ac0b227a4283d755596ab4e1652c2c465
trial=7fb111987d95b455b920f85956f0fd2afb040429
optimized=4597284d5beb0b9b18c54bb468d416461fd53037
checked=16da05f9627ab7553d9512a724de658eb4194a1e
git diff --exit-code "$optimized" "$checked" -- python rust
tmp=$(mktemp -d)
git worktree add --detach "$tmp/previous" "$first^"
git worktree add --detach "$tmp/initial" "$trial"
git worktree add --detach "$tmp/checked" "$checked"
for variant in previous checked
do
  tree="$tmp/$variant"
  (
    cd "$tree"
    cabal build exe:qmtl-kernel
    uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels-$variant"
    uv venv --python 3.11 "$tmp/runtime-$variant"
    uv pip install --no-index --python "$tmp/runtime-$variant/bin/python" "$tmp"/wheels-"$variant"/*.whl
  )
  mkdir "$tmp/probe-$variant"
  git -C "$tree" archive HEAD rust/qmtl-sdk | tar -x -C "$tmp/probe-$variant"
  crate="$tmp/probe-$variant/rust/qmtl-sdk"
  cp "$tmp/checked/scripts/run_command_cost.rs" "$crate/examples/"
  cargo build --release --locked --manifest-path "$crate/Cargo.toml" \
      --target-dir "$tmp/build-$variant" --example run_command_cost
  cp "$tmp/build-$variant/release/examples/run_command_cost" "$tmp/bin-$variant"
done
(
  cd "$tmp/initial"
  PYTHONPATH="$PWD/python" uv run --locked python -m scripts.run_progress_probe \
      --tools "$tmp/runtime-previous/bin" --before "$tmp/previous/python/qmtl" \
      --commands --groups 192 --replays 4096
)
cd "$tmp/checked"
bash scripts/check_install.sh
export PYTHONPATH="$PWD/python"
for order in '' '--reverse'
do
  uv run --locked python -m scripts.run_progress_probe --tools "$tmp/runtime-previous/bin" \
      --before "$tmp/previous/python/qmtl" --commands --groups 192 --replays 4096 $order
  uv run --locked python -m scripts.run_command_probe "$tmp/runtime-checked/bin" \
      "$tmp/bin-previous" "$tmp/bin-checked" --groups 384 $order
done
```
