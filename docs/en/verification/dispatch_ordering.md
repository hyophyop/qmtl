# Reconciliation after disconnects and late acceptance

[M14](../roadmap.md#m14) checks the [recording dispatch boundary](../architecture/execution.md). **Repeating a position cannot extend its expiry. Late acceptance cannot restart waiting after a confirmed fill.** No venue or host trials or real orders are involved.

## Replaying the same inputs three ways

[Independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/dispatch_ordering.json) start with capacity 6 and a buy reservation of 5. The [arithmetic checks](https://github.com/hyophyop/qmtl/blob/next/tests/test_dispatch_ordering_contract.py) use no kernel or journal. The [boundary tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_dispatch_ordering.py) compare full kernel replay, individual journal commits and allowed ready prefixes across restart. They compare replies, attribution, reservations and outbound bytes at each step and repeat committed keys. Duplicate commands produced zero new dispatches.

Before the fix, 12 of 18 quote cases and all 7 notice cases differed. Times below are synthetic μs. All 25 matched after the fix.

| Input | First difference and impact | After correction |
| --- | --- | --- |
| Position 1 expires at 10, resync at 11 with expiry 20 | Accepted the change and issued at 12 | `quote_conflict` then `gap`, zero outbound bytes, 5 still reserved |
| Advance to 2 then resync to 1 | Went back and issued on position 1 | `stale_quote`, retain 2. Preserve the highest observed sequence even during a gap |
| F fills 1 at 5, ordinary acceptance at 8, duplicate and conflicting F then G fills 2 from 9 | `not_active` from 9, missed G, usage 1 | Distinguish duplicate from conflict, apply F and G once each, used 3, reserved 2, available 1 |
| Ordinary acceptance at 5, amendment at 24 and 25 | Issued at 24, already consumed at 25 | `not_active` at 24, issue once at 25, reserve 3 after a fill of 2 during the pending amendment and its rejection |

- After explicit session replacement a retired session cannot rewind the cut. Other markets and separately authorized risk reduction keep their own checks. Duplicates cannot clear a gap or conflict.
- Reconciliation must finish before deciding in either order of applying the order and inventory halves. Checks cover fills during cancellation, late and conflicting acceptance, full fills, final rejection and revocation of cancellation rights.
- After separating the selected position we checked three successive changes with nine choices each against five command source positions. Every frame matched in 3,645 histories before and after simplification. This is a regression comparison between implementations.

## Cost of rereading the same history after recovery

The [repeated read experiment](https://github.com/hyophyop/qmtl/blob/next/scripts/dispatch_view.py) compares sets of four reads in 32 alternating pairs after reopening and verifying eight rows. Every read takes the SQLite snapshot and checks equality of the full result. Rows, tail, configuration and kernel liveness are checked. The first read after an append replays the history. Only an identical, fully replayed history can yield fresh caller-owned views of immutable records. Tests cover row tampering, another writer appending, caller mutation and kernel exit.

| Path | One read p50 / p95 (ms) | Four reads p50 / p95 (ms) | Total kernel request / response bytes |
| --- | ---: | ---: | ---: |
| Replay every time | 1.200 / 3.905 | 6.064 / 11.478 | 134,784 / 246,016 |
| Same verified history | 0.078 / 0.382 | 0.368 / 1.269 | 0 / 0 |

One sample with other checks running on macOS 26.5.2 arm64, Python 3.11.18, GHC 9.14.1, local processes and WAL. Timed reads include row retrieval, validation, decoding, kernel round trips and byte accounting. Four-read totals include result comparisons and recording samples. Startup, initial recovery and final report output are excluded. Zero counts additional interprocess traffic. Storage and memory costs remain. This does not establish order deadlines or live latency.

## Reproduction

Use the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md). Timing samples vary by run.

```sh
cabal build all
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python:$PWD"
uv run --locked python -m pytest -q tests/test_dispatch_ordering_contract.py tests/runtime/test_dispatch*.py tests/runtime/test_ready_dispatch.py
uv run --locked python -m scripts.dispatch_view
```
