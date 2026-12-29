# Deadlines for waiting on an accepted run

A 20 ms [wait on an accepted run](../contracts/strategy_authoring.md) read twice, at 0 and 20 ms, and returned success from the second read. After the fix there was no read at 20 ms. In the [independent clock cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/wait_deadline.json), validation at 19 ms succeeded. Validation at or after 20 ms returned a timeout identifying the original request and run.

## A slow response and a second run

The installed synchronous and asynchronous Python and Rust clients received the same two receipts. A local HTTP peer first showed A as complete and then as accepted. All four paths sampled again, reporting a timeout for a zero wait, acceptance when targeting the accepted stage, then `read_revoked` on loss of access.

The peer withheld A's next response until it received a read for B. With a 750 ms budget, Python returned after 751.914 and 750.646 ms and Rust after 751.094 and 752.412 ms, synchronous then asynchronous. All four read B and checked the original A again. Both asynchronous paths also cancelled a separate wait for A and repeated the sequence. There were no submissions, resumes, orders or reference writes.

- In addition to a health check, each synchronous path made eight lookups and each asynchronous path eleven. Including health, request and immediately available response bodies totaled 463 and 30,510 B synchronously and 631 and 43,568 B asynchronously. Withheld bodies were 6,529 and 13,058 B as prepared. Delivery after disconnect was unknown.
- Python reuses workers per session. Expired queued tasks do not perform a lookup. Already dispatched reads can occupy a worker until they finish. Rust applies one deadline to the whole asynchronous wait. Both check the clock again after validation. These checks exclude research session waits and live trading deadlines.

## Cost of a single read on the same run

The test used an installed local recording server and a completed run on Darwin 25.5.0 arm64, Python 3.11.18. For each size it cycled through all six orders of three paths, warmed each up 12 times and measured 384 calls per path. Round two reversed the schedule. Cells give p50 / p95 / p99 in ms from the read through validation, run ID check, log write and flush.

| Round | Rows | Direct read | New worker each time | Session reuse |
| --- | --- | --- | --- | --- |
| 1 | 6 | 7.923 / 22.104 / 45.160 | 8.292 / 27.222 / 77.106 | 8.008 / 25.150 / 62.482 |
| 1 | 96 | 16.722 / 47.354 / 75.621 | 17.145 / 54.030 / 79.064 | 16.609 / 43.445 / 61.931 |
| 2 | 6 | 7.924 / 18.941 / 51.545 | 8.332 / 25.260 / 48.880 | 8.342 / 22.438 / 67.747 |
| 2 | 96 | 17.052 / 51.644 / 121.728 | 17.529 / 46.980 / 94.861 | 17.670 / 39.613 / 59.482 |

All paths used one lookup with a 56 B request body and 6,942 or 68,322 B total HTTP including headers. A separate check counted 12 new threads for 12 sequential calls after warmup with per-call workers and zero with reuse. The 96-row p99 fell in both rounds. The six-row p99 rose in the second round and both medians rose slightly that round. These results on a busy shared host do not establish a uniform speedup.

In the [comparison data](https://github.com/hyophyop/qmtl/tree/next/verification/m34-wait-deadline), `session` covers the table and `installed` covers withheld responses. The initial 192-call `sample` runs tested per-call workers followed by session reuse, including direct reads and zero waits. Three `exploration` rounds compared reuse while still decoding summaries again. The 96-row p99 rose in all three. The final version decides from the validated progress already in memory.

## Reproduction

Use the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md). The table used a fixed M33 installation. These commands rebuild from the same server and core sources. Absolute times vary by environment.

```sh
first=10923e64d9e0eb33ac8c284978f1c214dd4f19c8
drivers=93d3ca695038ed43bd2ade697262e65db3e13509
session=751cbb564ba58e72967895a64d0a9d0a1d6148dc
paired=08f8b4e297661051d2ca7a5cfd59e80234ac7580
git show "${first}:python/qmtl/waiting.py"
git diff "$drivers" "$session" -- python/qmtl
tmp=$(mktemp -d)
git worktree add --detach "$tmp/checked" "$paired"
git archive "$drivers" python/qmtl | tar -x -C "$tmp"
cd "$tmp/checked"
bash scripts/check_install.sh
uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels"
uv venv --python 3.11 "$tmp/runtime"
uv pip install --no-index --python "$tmp/runtime/bin/python" "$tmp"/wheels/*.whl
export PYTHONPATH="$PWD/python"
for order in '' '--reverse'
do
  uv run --locked python -m scripts.wait_deadline_probe --tools "$tmp/runtime/bin" \
      --before "$tmp/python/qmtl" --groups 384 $order
done
```
