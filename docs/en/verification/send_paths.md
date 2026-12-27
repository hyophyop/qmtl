# M12 mock sending and unresolved reserves

**Keep warming and dynamic routing off at both 3 and 10 levels.** We replayed each of 588 conditions three times. No first new order reached the peer in 5ms. Eight first cancellations met the deadline. Increasing warm reads beyond one per lane did not raise the number of first orders that used a warmed connection. These trials cannot estimate exchange acceptance speed or fill probability.

## Which records survive

[Execution authority](../architecture/execution.md) and [physical routing](../architecture/network.md) have distinct owners. `Intent.request` fixes the logical command independent of clock and link. `Pool.prepare` proposes one available slot. Neither preparation nor health reads change reservations or authority. New and amended orders leave the last free shared link available. Split pools give cancellations dedicated connections.

After acquiring the writer, `Journal.issue` checks the current slot, generation, time and final ledger inputs. A permitted issuance persists the order, command fingerprint, epoch, reserve and single physical attempt in one commit. `Recorder.send` rechecks route and expiry before writing and between short writes. Losing the path never causes automatic rerouting or another write. Repeating a command returns its earlier decision. A changed body is a conflict.

The [process loss test](https://github.com/hyophyop/qmtl/blob/next/scripts/send_loss.py) killed the sender after the peer received 0, 12 or 80 of 80 bytes. All three cases consumed once on B generation 2, recovered on C generation 3 and reissued zero times. Five units remained reserved. Two identical late notices applied a fill of two once and left three reserved. Returning a physical slot alone cannot release an account reserve.

## From signal to peer receipt

The [protocol](https://github.com/hyophyop/qmtl/blob/next/verification/m12-send/protocol.json) gives each trial a fresh account and four local socket pairs. Issue n simultaneous orders at the first signal. At 10ms × n, release n cancels and n replacements together. Serve cancellations first. Allow 2n overlapping reserves. Exercise steady operation, 12ms idle, a market switch replacing connection 0, a 20ms body delay on two connections, a stalled first cancel body, an interrupted first cancel write and a failed health read.

[Archived trials](https://github.com/hyophyop/qmtl/blob/next/verification/m12-send/runs/manifest.json) used `e3e02515`, Darwin 25.5.0 arm64 with 10 CPUs, Python 3.11.18, SQLite 3.55.0 WAL FULL with fullfsync and the Haskell kernel. Only a same-host peer was involved. Values below are p50 / p99 in ms from scheduled release through receipt of all 80 bytes. Refresh ends on the last of all cancellations and replacements. Missing deliveries count as deadline failures and do not enter quantiles. Response bodies and account reconciliation occur separately.

| Levels | Trials | First new | First cancel | Full refresh | Missing each for cancel and refresh | Misses new / cancel / refresh |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 882 | 12.780 / 20.144 | 11.825 / 22.998 | 58.552 / 76.055 | 126 | 882 / 874 / 882 |
| 10 | 882 | 12.820 / 21.784 | 25.848 / 71.859 | 228.683 / 320.832 | 126 | 882 / 882 / 882 |

- First new and first cancel each have a 5ms objective. Refresh has 8ms. Authority expiry is checked separately. Of 34,398 commands, 34,146 arrived. Responses completed for 33,894 and timed out after the header for 252. Another 252 had interrupted writes and retained unresolved obligations. Separate synthetic notices reconciled the account after transport termination.
- At most three slots were occupied. The 612 reconnections cost at most 0.404ms each and occurred at most once per trial. Each trial ended with zero outstanding slots and four connections. At most 7 and 25 released commands had yet to start at 3 and 10 levels. The longest waits to start were 118.054ms and 439.868ms.
- Per-trial p99 was 298.714ms CPU and 858.991ms elapsed including setup, reconciliation, instrumentation, kernel, journal and close. Peak sender RSS reached 47,120,384 bytes. Commands and replies used 2,731,680 / 101,934 bytes, logical commands 11,739,420 bytes and serialized events and states 172,040,638 bytes. Observed database and sidecar size peaked at 1,775,536 bytes per trial. Physical disk traffic and aggregate child memory were outside scope.

## What got faster

Median paired differences in ms subtract the control from the candidate while matching all other conditions. First new and CPU use every pair. Cancellation and refresh use pairs with deliveries in both arms. These differences may diverge from subtraction of aggregate quantiles.

| Change | All / delivered refresh pairs | First new | First cancel | Refresh | CPU | Pairs with slower refresh |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Shared → split | 882 / 756 | −0.043 | −0.360 | −0.419 | −0.966 | 357 |
| Selection off → observe | 588 / 504 | −0.057 | −0.015 | −0.085 | +0.161 | 246 |
| Selection off → apply | 588 / 504 | −0.067 | −0.092 | −0.081 | −0.312 | 247 |
| Warm off → 1 per lane | 252 / 216 | +0.064 | +0.183 | +0.566 | +0.256 | 114 |
| Warm off → 2 per lane | 252 / 216 | +0.026 | +0.156 | +0.347 | +2.419 | 110 |
| Warm off → 4 per lane | 252 / 216 | −0.045 | −0.071 | −0.648 | +0.206 | 105 |

- A 3ms pre-signal window leaves 500μs of lead time and allows 1ms of CPU and at most eight optional reads. Ready demand, occupied slots, generation changes or insufficient capacity stop preparation. `observe` sends no reads. Applying 1, 2 and 4 reads per lane attempted 540, 1,044 and 2,052 reads across both lanes with 36 failures each. Total traffic was 52,920 bytes and peak window CPU 290.667μs. Reopening after a failed read took at most 25.542μs.
- All three settings delivered 216/252 first orders and 180/216 first cancels over warmed links of the same generation. Of 34,146 received commands, 26,775 reused a connection that had carried an earlier command and 9,949 used one with a successful health read. A new socket never inherited warmth from the retired generation after a market switch.
- Selection compares two recent completions and protects a baseline link skipped for four turns. Observation made zero changes. Application changed 3,752 choices. With delayed responses, traffic on slow links 0 and 2 dropped from 661/1,638 to 504/1,638, while refresh p99 rose from 265.578 to 300.004ms. Selection calls alone took 159.500μs at p99 across all trials, above the 100μs objective.
- In an [isolated selector comparison](https://github.com/hyophyop/qmtl/blob/next/scripts/send_selector.py), indexing eligible lanes from `fccb24b2` to `d7fee22b` reduced median preparation p99 from 10,458 to 6,916ns and CPU per command from 15,709 to 9,686ns in the shared pool with selection off. Applied selection changed from 11,375 to 7,542ns and 17,825 to 10,939ns. Physical choices and candidate digests matched for 6 settings × 4,096 proposals × 5 rotations × 3 pairs. A separate 128-step allocation trace increased from 9,325 to 9,643 peak bytes.

## Reproducing the checks

Use the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md). `--full` includes the 13 paired comparisons, group distributions and reasons for holding each profile. `send_capture` starts a fresh experiment in a clean working tree and leaves the archived run intact.

```sh
cabal build all
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
export PYTHONPATH="$PWD/python:$PWD"
uv run --locked python -m scripts.send_report --full
uv run --locked python -m pytest -q tests/runtime/test_dispatch_mock.py tests/runtime/test_dispatch_pool.py tests/scripts/test_send_report.py
uv run --locked python -m scripts.send_capture "$(mktemp -d)/new"
```

Hold candidates on deadline misses, unresolved obligations or excessive cost. When evidence expires or protected capacity is lost, stop optional reads and dynamic selection and use the verified rotation. Live accounts, external networks, TLS and exchange performance remain untested. See [stage costs](network_measurements.md) and [future experiments](network_cost.md).
