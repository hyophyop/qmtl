# M9 recording latency and recovery

[Investigation](https://github.com/hyophyop/qmtl/issues/2152) and [recording improvement](https://github.com/hyophyop/qmtl/issues/2157). **Group already available inputs within the permitted commit boundary. Live deadline compliance remains unproven.** Only files and local sockets received commands. No exchange orders were sent.

At normal arrivals, median required decision time fell from 31.546 to 22.702ms for files and from 31.426 to 22.141ms for sockets. On burst sockets the median fell from 38.535 to 29.032ms while p99 rose from 70.077 to 82.110ms. Both versions missed 704/704 deadlines across sinks at each of normal and burst arrivals. M9 also missed 688/704 with individual releases.

## First deadline crossings

We rechecked the [M7 observations](https://github.com/hyophyop/qmtl/blob/next/verification/m7-product/load/actions.json.gz) against the [account actions](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/account_actions.json). Each sink had 512 new, 256 amend, 256 replace, 128 hedge and 256 cancel decisions. Replacement gets 8ms from the changed quote through cancellation and the last byte of the new order. The others get 5ms. Equality passes. Times are in ms.

| Sink | Required | Missed | p50 / p99 / max | Before final call | In call | First byte | Remaining write |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| File | 1408 | 1357 (96.4%) | 14.978 / 49.285 / 71.102 | 1083 | 264 | 7 | 3 |
| Socket | 1408 | 1351 (96.0%) | 14.908 / 49.183 / 67.630 | 1068 | 280 | 3 | 0 |

The table partitions 2,708 misses. All 108 timely cases and the 13 first crossing after return were standalone cancels. Sample indices start at zero.

- New decision 0 reached 5.142042 at return from the X quote and 10.217250 on entry to the final `open` call. Amend 2 entered the last call at 4.983625 and returned at 10.092542.
- Cancel 121 returned from the journal at 4.989708, wrote the first byte at 5.002000 and finished at 5.005625. Cancel 377 wrote the first byte at 4.996375 and finished at 5.004292. Little time remained after confirmation. The old observations could not separate waits inside a call, so we measured those intervals.

## Reproduced conditions

We used the [comparison inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/ready_dispatch.json) and [measurement rules](latency.md). [M8](https://github.com/hyophyop/qmtl/commit/8da5b6ddb6bf80d989112ecd56b6d981adc3c356) and [measured M9](https://github.com/hyophyop/qmtl/commit/fdd0b9638e68ca726c2feaa1d0baa194739d9a44) ran on the same macOS 26.5.2 arm64 host with Python 3.11.18, SQLite 3.55.0, GHC 9.14.1 and Cabal 3.18.2.0. Processes and temporary journals were isolated. Cores were unpinned. The Mac13,1 had 10 physical cores. Dispatch ran from 23:43:27 to 23:56:21 UTC on 2026-12-26 with one-minute load averages of 5.6–11.8.

For four order paths × two sinks × three arrival schedules we rotated six configurations and then reversed the order. Sixteen cycles gave 32 repetitions per cell and 4,608 episodes. Each episode spanned setup through replay and duplicate checks after transmission. Files used unbuffered writes and sockets formed a local pair. Return from the last write says nothing about durable storage at the destination or venue acceptance.

- `original` times each release at call entry as in M7. `normal` schedules successive triggering groups 12ms apart. `burst` uses zero spacing. A group depending on the previous command opens only after that transmission completes. The deadline includes all subsequent waiting.
- `previous` runs M8, `single` uses individual M9 calls and `ready` offers available inputs to M9 immediately. All use WAL, `synchronous=FULL` and `fullfsync=ON`. The `_plain` controls remove only internal probes. Outer clocks, journal and command logs remain. M8 `process_wal` uses weaker `NORMAL` synchronization and is excluded from adoption.
- Before timing we checked full kernel replay against independent state and command expectations. Every episode compared all responses, all transmitted bytes, replay and retries. [Raw data and summaries](https://github.com/hyophyop/qmtl/tree/next/verification/m9-dispatch) preserve build fingerprints, order, timestamps, thread CPU, traffic and load.

## Required decisions

Each configuration, schedule and sink had 2,528 inputs, 416 commands and 352 required decisions. Unissued, incomplete, missing and duplicate counts were all zero. There were separately 128 competing request refusals and 32 withdrawn hedges. Unissued or incomplete decisions must stay in the denominator as misses. Inconsistent evidence invalidates the experiment. The table compares M8 and M9 with grouping enabled. Percentiles use nearest rank. The sample size does not support p99.9.

| Arrival | Sink | Action | Count | M8 p50 / p99 / max | M8 missed | M9 p50 / p99 / max | M9 missed |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| original | record | required | 352 | 15.777 / 58.738 / 262.865 | 344 (97.7%) | 15.646 / 54.230 / 116.356 | 345 (98.0%) |
| original | record | new | 128 | 16.292 / 27.898 / 98.766 | 128 (100.0%) | 16.573 / 29.346 / 40.150 | 128 (100.0%) |
| original | record | amend | 64 | 10.764 / 58.738 / 58.738 | 64 (100.0%) | 11.155 / 23.668 / 23.668 | 64 (100.0%) |
| original | record | replace | 64 | 27.360 / 262.865 / 262.865 | 64 (100.0%) | 36.961 / 116.356 / 116.356 | 64 (100.0%) |
| original | record | hedge | 32 | 16.512 / 32.863 / 32.863 | 32 (100.0%) | 15.928 / 26.977 / 26.977 | 32 (100.0%) |
| original | record | cancel | 64 | 5.429 / 12.511 / 12.511 | 56 (87.5%) | 5.418 / 9.933 / 9.933 | 57 (89.1%) |
| original | socket | required | 352 | 15.695 / 54.609 / 89.790 | 343 (97.4%) | 15.605 / 60.651 / 67.117 | 343 (97.4%) |
| original | socket | new | 128 | 16.568 / 31.599 / 31.977 | 128 (100.0%) | 16.567 / 29.904 / 30.225 | 128 (100.0%) |
| original | socket | amend | 64 | 10.606 / 41.787 / 41.787 | 64 (100.0%) | 11.004 / 25.388 / 25.388 | 64 (100.0%) |
| original | socket | replace | 64 | 37.125 / 89.790 / 89.790 | 64 (100.0%) | 31.227 / 67.117 / 67.117 | 64 (100.0%) |
| original | socket | hedge | 32 | 15.991 / 22.334 / 22.334 | 32 (100.0%) | 16.519 / 34.685 / 34.685 | 32 (100.0%) |
| original | socket | cancel | 64 | 5.268 / 7.156 / 7.156 | 55 (85.9%) | 5.376 / 11.382 / 11.382 | 55 (85.9%) |
| normal | record | required | 352 | 31.546 / 84.249 / 122.893 | 352 (100.0%) | 22.702 / 79.201 / 100.334 | 352 (100.0%) |
| normal | record | new | 128 | 27.672 / 62.007 / 63.180 | 128 (100.0%) | 16.898 / 52.753 / 75.399 | 128 (100.0%) |
| normal | record | amend | 64 | 34.049 / 78.768 / 78.768 | 64 (100.0%) | 27.496 / 79.201 / 79.201 | 64 (100.0%) |
| normal | record | replace | 64 | 32.860 / 122.893 / 122.893 | 64 (100.0%) | 30.259 / 100.334 / 100.334 | 64 (100.0%) |
| normal | record | hedge | 32 | 37.374 / 52.596 / 52.596 | 32 (100.0%) | 33.375 / 57.173 / 57.173 | 32 (100.0%) |
| normal | record | cancel | 64 | 13.529 / 78.203 / 78.203 | 64 (100.0%) | 16.029 / 83.657 / 83.657 | 64 (100.0%) |
| normal | socket | required | 352 | 31.426 / 79.122 / 83.199 | 352 (100.0%) | 22.141 / 67.948 / 78.826 | 352 (100.0%) |
| normal | socket | new | 128 | 27.450 / 56.304 / 74.181 | 128 (100.0%) | 16.277 / 35.196 / 35.530 | 128 (100.0%) |
| normal | socket | amend | 64 | 33.169 / 83.199 / 83.199 | 64 (100.0%) | 27.086 / 53.252 / 53.252 | 64 (100.0%) |
| normal | socket | replace | 64 | 33.151 / 83.076 / 83.076 | 64 (100.0%) | 23.049 / 71.127 / 71.127 | 64 (100.0%) |
| normal | socket | hedge | 32 | 38.998 / 59.876 / 59.876 | 32 (100.0%) | 33.825 / 47.057 / 47.057 | 32 (100.0%) |
| normal | socket | cancel | 64 | 15.906 / 79.062 / 79.062 | 64 (100.0%) | 16.408 / 78.826 / 78.826 | 64 (100.0%) |
| burst | record | required | 352 | 37.691 / 88.724 / 126.352 | 352 (100.0%) | 29.007 / 72.371 / 91.692 | 352 (100.0%) |
| burst | record | new | 128 | 38.931 / 81.302 / 126.352 | 128 (100.0%) | 28.937 / 45.855 / 62.409 | 128 (100.0%) |
| burst | record | amend | 64 | 32.786 / 66.013 / 66.013 | 64 (100.0%) | 27.299 / 58.832 / 58.832 | 64 (100.0%) |
| burst | record | replace | 64 | 37.396 / 108.764 / 108.764 | 64 (100.0%) | 23.767 / 72.371 / 72.371 | 64 (100.0%) |
| burst | record | hedge | 32 | 37.837 / 53.997 / 53.997 | 32 (100.0%) | 32.693 / 51.745 / 51.745 | 32 (100.0%) |
| burst | record | cancel | 64 | 16.985 / 89.200 / 89.200 | 64 (100.0%) | 15.292 / 91.692 / 91.692 | 64 (100.0%) |
| burst | socket | required | 352 | 38.535 / 70.077 / 81.830 | 352 (100.0%) | 29.032 / 82.110 / 103.836 | 352 (100.0%) |
| burst | socket | new | 128 | 39.486 / 70.671 / 81.830 | 128 (100.0%) | 28.980 / 41.344 / 69.915 | 128 (100.0%) |
| burst | socket | amend | 64 | 33.184 / 51.795 / 51.795 | 64 (100.0%) | 27.089 / 72.518 / 72.518 | 64 (100.0%) |
| burst | socket | replace | 64 | 45.015 / 64.843 / 64.843 | 64 (100.0%) | 29.686 / 49.089 / 49.089 | 64 (100.0%) |
| burst | socket | hedge | 32 | 39.420 / 68.755 / 68.755 | 32 (100.0%) | 33.543 / 60.255 / 60.255 | 32 (100.0%) |
| burst | socket | cancel | 64 | 28.260 / 72.603 / 72.603 | 64 (100.0%) | 18.866 / 103.836 / 103.836 | 64 (100.0%) |

## Waiting and commit cost

The first three times are medians of queueing, kernel round trips and transaction exit per required decision. Only actual spans within one decision were added. The final four columns count decisions late before the last call, first late after its return, over budget from commit spans alone and over budget from kernel spans alone. Counts can overlap.

| Arrival | Sink | Arm | Queue | Kernel | Commit | Before | After | Commit alone | Kernel alone |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| original | record | previous | 0.000 | 0.450 | 14.586 | 281 | 0 | 321 | 0 |
| original | record | ready | 0.000 | 0.436 | 14.530 | 279 | 0 | 318 | 0 |
| original | socket | previous | 0.000 | 0.447 | 14.568 | 276 | 0 | 308 | 2 |
| original | socket | ready | 0.000 | 0.443 | 14.440 | 276 | 0 | 318 | 2 |
| normal | record | previous | 11.542 | 0.439 | 14.634 | 340 | 0 | 321 | 0 |
| normal | record | ready | 11.593 | 0.265 | 5.501 | 343 | 0 | 228 | 0 |
| normal | socket | previous | 11.719 | 0.467 | 14.694 | 345 | 0 | 328 | 3 |
| normal | socket | ready | 11.607 | 0.266 | 5.402 | 346 | 0 | 207 | 0 |
| burst | record | previous | 21.493 | 0.466 | 14.469 | 346 | 0 | 321 | 1 |
| burst | record | ready | 21.707 | 0.263 | 5.507 | 343 | 0 | 222 | 0 |
| burst | socket | previous | 21.828 | 0.477 | 14.647 | 348 | 0 | 314 | 1 |
| burst | socket | ready | 21.821 | 0.270 | 5.526 | 346 | 0 | 235 | 0 |

The kernel interval includes serialization, process communication, decisions and authority checks. Other intervals separate preparation and insertion, readback, transaction exit, return, first byte and remaining write. The first crossing is the first observed interval whose end exceeds the deadline. Queueing and gaps between calls count once.

With individual M9 calls, 644 of 704 decisions first crossed during transaction exit. For normal arrivals 574 were already late before processing began, as were 566 in bursts. Earlier independent events still queued. For normal files, median overall processing fell but last input lag rose from 9.969 to 12.049ms.

For individual M8 file releases, median transaction exit took 4.990ms, median calling thread CPU was 0.241ms and the median within-span wall time less CPU was 4.742ms. Weaker synchronization reduced median exit to 0.033ms but still missed 11/352 for normal files. The result is sensitive to synchronization. These clocks cannot distinguish device waits, other OS work and scheduling. Removing internal probes still missed all M9 deadlines at normal and burst arrivals. Prioritize testing storage paths with equivalent durability under loads that queue independent commits. Each new environment requires another check of final input lag, tails and recovery.

### Backlog and end-to-end time

Peak is the maximum number of incomplete inputs, including releases during service. If completion immediately releases more inputs at the same timestamp we count the backlog as continuous. Drain runs from first peak to first empty. Maximum wait spans arrival to service entry. Last lag spans the final arrival to its completion. Processing starts after setup and ends at final completion. Verified starts before setup and includes replay and duplicate checks. All columns except peak and maximum wait use medians across episodes.

| Arrival | Sink | Arm | Peak | Drain | Max wait | Last lag | Processing | Verified |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| original | record | previous | 1 | 5.597 | 0.000 | 5.354 | 111.061 | 169.964 |
| original | record | ready | 1 | 5.607 | 0.000 | 5.313 | 111.985 | 169.899 |
| original | socket | previous | 1 | 5.815 | 0.000 | 5.335 | 111.975 | 169.321 |
| original | socket | ready | 1 | 5.876 | 0.000 | 5.411 | 112.443 | 168.829 |
| normal | record | previous | 11 | 73.821 | 69.923 | 9.969 | 113.450 | 171.449 |
| normal | record | ready | 11 | 63.839 | 78.568 | 12.049 | 92.374 | 149.033 |
| normal | socket | previous | 11 | 73.434 | 77.019 | 8.622 | 113.949 | 171.383 |
| normal | socket | ready | 11 | 64.054 | 68.138 | 8.606 | 91.632 | 148.221 |
| burst | record | previous | 11 | 107.933 | 120.863 | 11.963 | 111.344 | 168.176 |
| burst | record | ready | 11 | 86.232 | 86.174 | 12.291 | 92.140 | 149.764 |
| burst | socket | previous | 11 | 109.530 | 71.673 | 10.556 | 112.447 | 172.125 |
| burst | socket | ready | 11 | 86.030 | 96.995 | 10.060 | 91.203 | 148.154 |

### Matched decision pairs

Each row subtracts reference time from the time in the indicated arm. Each comparison matches 352 pairs by input, sink, cycle and direction. Negative values mean faster completion. `ready` and `single` vary the commit unit in the same build. Comparisons with `_plain` vary internal probes. The weaker control varies synchronization. `original` exposes implementation cost without grouping opportunities. Changes in host conditions over time contribute to differences.

| Arrival | Sink | Arm | Reference | Delta p50 | Faster | Slower | Max delta |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| original | record | ready | previous | -0.006 | 177 | 175 | 61.824 |
| original | record | ready | single | -0.005 | 178 | 174 | 63.493 |
| original | record | previous | previous_plain | -0.011 | 177 | 175 | 37.831 |
| original | record | ready | ready_plain | 0.048 | 171 | 181 | 18.969 |
| original | record | process_wal | previous | -15.045 | 352 | 0 | -3.962 |
| original | socket | ready | previous | 0.076 | 164 | 188 | 24.424 |
| original | socket | ready | single | -0.039 | 181 | 171 | 20.637 |
| original | socket | previous | previous_plain | -0.059 | 184 | 168 | 46.691 |
| original | socket | ready | ready_plain | 0.026 | 170 | 182 | 15.695 |
| original | socket | process_wal | previous | -14.899 | 351 | 1 | 6.202 |
| normal | record | ready | previous | -8.385 | 310 | 42 | 26.718 |
| normal | record | ready | single | -7.946 | 318 | 34 | 25.964 |
| normal | record | previous | previous_plain | 0.146 | 171 | 181 | 38.785 |
| normal | record | ready | ready_plain | 0.064 | 170 | 182 | 35.294 |
| normal | record | process_wal | previous | -28.880 | 348 | 4 | 60.754 |
| normal | socket | ready | previous | -8.986 | 327 | 25 | 24.476 |
| normal | socket | ready | single | -9.253 | 322 | 30 | 20.862 |
| normal | socket | previous | previous_plain | 0.103 | 173 | 179 | 48.347 |
| normal | socket | ready | ready_plain | -0.100 | 184 | 168 | 28.472 |
| normal | socket | process_wal | previous | -28.441 | 352 | 0 | -5.589 |
| burst | record | ready | previous | -7.731 | 308 | 44 | 26.827 |
| burst | record | ready | single | -8.246 | 311 | 41 | 32.344 |
| burst | record | previous | previous_plain | -0.342 | 193 | 159 | 90.007 |
| burst | record | ready | ready_plain | 0.155 | 165 | 187 | 29.931 |
| burst | record | process_wal | previous | -35.998 | 352 | 0 | -8.360 |
| burst | socket | ready | previous | -8.755 | 299 | 53 | 39.541 |
| burst | socket | ready | single | -7.827 | 298 | 54 | 47.811 |
| burst | socket | previous | previous_plain | 0.563 | 151 | 201 | 45.024 |
| burst | socket | ready | ready_plain | 0.222 | 162 | 190 | 49.884 |
| burst | socket | process_wal | previous | -36.642 | 352 | 0 | -8.385 |

## Preserved behavior and limits

Under the [recording contract](../architecture/execution.md) only a contiguous prefix of an available quote, reservation and send attempt may combine. The recorder must never wait for more input. It must stop even at a refused attempt. Authority changes, trades, replies and ownership transfers are barriers. The caller must advance the source by the length returned by `Journal.apply_ready`. Inputs already acknowledged individually or unavailable for replay retain individual commits.

For normal and burst arrivals the four paths used 64 journal commits instead of 79 and 18 critical commits instead of 33. New orders took one, overlapping replacements two, and replacements waiting for cancellation finality six. Per circuit per sink, kernel requests fell from 14,165 to 13,576 bytes and replies from 23,162 to 22,832 bytes. The same 13 commands used 4,346 bytes. Individual releases saved no traffic.

[Interruption tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_ready_dispatch.py) suppressed a middle row, skipped the final position or denied commit. Each left zero new rows and zero new reservations and sent once after recovery. Killing after commit, after one byte or after the full write left three new rows, four units reserved and an obligation to reconcile, with zero resends. Tests also cover full replay size limits, expiry, revocation and request conflicts. Hardware loss and exchange effects are outside the test.

## Separate SDK comparison

In a pseudo-distributed deployment we looked up, resumed and traced fit, forecast and grade results from the research example. Each block ran nine calls four times. All six orderings of idle, FULL and weaker recording ran four times for 24 blocks per mode. Another process woke 24 times at 10ms intervals and committed quotes only in the recording arms. We verified 396 request body bytes and 13,967 response body bytes per nine calls plus answer digests. No order deadline applies.

| Mode | Calls | p50 / p99 / max | Header wait p50 / p99 / max | CPU p50 | Overlap with commit | 36 calls p50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| idle | 864 | 2.438 / 3.106 / 3.615 | 2.150 / 2.670 / 3.314 | 0.259 | 0 | 87.721 |
| full | 864 | 2.003 / 2.965 / 3.199 | 1.747 / 2.533 / 2.682 | 0.246 | 628 | 73.402 |
| process_wal | 864 | 2.425 / 3.055 / 3.499 | 2.149 / 2.659 / 2.964 | 0.257 | 225 | 86.820 |

In the FULL arm 628 calls overlapped recording commits yet overall p99 was lower than in the idle arm. Median time was 2.033ms for overlapping calls and 1.922ms for the other 236 calls. Longer calls can also overlap by chance more often. Earlier large delays did not recur. This sample cannot confirm or exclude a common cause. On recurrence, retain scheduling waits at both SDK endpoints and per-service intervals by request.

## Reproduction

After [environment setup](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md), the first group of commands checks saved evidence. Run new comparisons in a fresh temporary directory. Timing distributions vary with the environment.

```sh
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.ready_history
uv run --locked python -m scripts.ready_trial verification/m9-dispatch
uv run --locked python -m pytest -q tests/scripts/test_ready_cost.py tests/runtime/test_ready_dispatch.py

work=$(mktemp -d)
git worktree add --detach "$work/m8" 8da5b6ddb6bf80d989112ecd56b6d981adc3c356
git worktree add --detach "$work/m9" fdd0b9638e68ca726c2feaa1d0baa194739d9a44
(cd "$work/m8" && cabal build exe:qmtl-kernel)
(cd "$work/m9" && cabal build exe:qmtl-kernel &&
  PYTHONPATH="$PWD/python" QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" \
  uv run --locked python -m scripts.ready_trial "$work/fresh" --capture "$work/m8")
git worktree remove "$work/m9"
git worktree remove "$work/m8"
```
