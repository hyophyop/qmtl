# Recovering the run behind an uncertain request

[Recovery rules](../contracts/strategy_authoring.md) · [Two-store expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/request_recovery.json) · [M29 #2209](https://github.com/hyophyop/qmtl/issues/2209)

## Two devices used one ID

Both devices used one project, subject and `paper` world. After the first device inspected the evaluation of `day1@7`, we revoked and restored read access. Submission stopped with `recheck_required`. Its `world.requests()` included `q7`, and the server had no receipt. The second device submitted `gap@7` as `q7`. We restarted the Gateway.

With the earlier packages, synchronous and asynchronous Python and Rust lookups on the first device returned the run for `gap@7`. All four now stop with `request_conflict`. A third device with no local reference can read `gap@7` under current authority.

| Lookup condition | Result on the first device or an independent device |
| --- | --- |
| No acceptance yet | `not_found` even with a damaged local reference |
| Same resolution | A name and pinned revision with explicit default action and placement yield the same receipt. Current authority permits reading across an earlier grant version. |
| One change to input, placement, action or strategy window | `request_conflict` for each |
| Damaged or publicly accessible matching reference | `recovery_required` |
| Missing reference or damage confined to a different ID or scope | Read the requested run. |
| Read access revoked | `read_revoked` even with a damaged local reference |

On each server the four paths read 15 cases for 60 lookups. Observations agreed, and the bytes and permissions of every reference survived lookup unchanged. We also rejected a malformed scope, a receipt with an inconsistent action and a dangling symlink against the current server. Single lookups do not enumerate the directory.

## Only the reply was lost after acceptance

We ran [the seven authoring steps](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_authoring.json) in a separate project. We dropped one reply to the Python `day1` evaluation. After `outcome_unknown` and Gateway restart, Rust looked up `q7` and retried with `day1@7`. The two receipts matched. Python worker placement and Rust revision 8 each conflicted. The Python wait timed out on the original run. Rust refused lookup after read revocation. This check involved no automatic resubmission or withdrawal.

An existing handle checks later replies against its receipt. **This test restarts with the server acceptance record intact.** Restoring a project to a point before that run is covered by [#2211](https://github.com/hyophyop/qmtl/issues/2211). Local references cannot restore server acceptance, ledgers or permissions.

## Lookup costs

[Records](https://github.com/hyophyop/qmtl/tree/next/verification/m29-request-recovery) include installed checks, timing and traffic. We used macOS arm64, Python 3.11, loopback HTTP and fixed input. The original path checked authority and responses. The fallback verifies the private reference after an additional `references` call to the previous server. The scoped variant uses `reference_scope` in the current reply. File sizes were 1,466 B for six rows and 51,887 B for 96 rows.

We called one path at a time. For each input we warmed up with all six permutations twice and ran 510 groups. Timing includes checking the returned run ID and writing and flushing a temporary log. Separate calls measured HTTP headers and bodies. Times below are p50 / p99 in milliseconds. The last two rows rebuild both servers from tracked sources.

| Pass | Rows | Original | Fallback | Scoped |
| --- | --- | --- | --- | --- |
| 1 | 6 | 7.137 / 28.968 | 10.797 / 46.975 | 7.446 / 31.126 |
| 1 | 96 | 16.738 / 53.464 | 21.928 / 63.265 | 16.999 / 56.264 |
| 2 | 6 | 7.525 / 39.617 | 10.761 / 64.006 | 7.476 / 48.897 |
| 2 | 96 | 11.566 / 32.463 | 15.620 / 43.263 | 13.057 / 36.999 |
| 3 | 6 | 5.210 / 17.123 | 7.279 / 26.701 | 5.572 / 14.725 |
| 3 | 96 | 13.630 / 34.803 | 17.899 / 55.158 | 14.949 / 39.658 |

The second pass reversed the permutation order. HTTP totals for six rows were 6,919 B original, 7,398 B fallback and 7,004 B scoped. The 96-row totals were 68,303 B, 68,782 B and 68,388 B respectively. Scoped replies saved one call and 394 B relative to fallback. Both p50 and p99 were lower across all six comparisons. Against the original path, verification added 85 B and p99 rose in five of six comparisons. The one-minute host load average near completion ranged from 30 to 117. Concurrent work and timing varied considerably. These results establish no real-time, venue latency or order effectiveness claim.

Use the [development setup](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md). The parent of the first commit precedes this change. The second added installed checks. The third includes the comparison tool. Use a checkout whose Python sources and kernel match the measured revision. Each installed version provided its own kernel for the first two passes. The reproduction command uses one kernel in both wheels.

```sh
verified=45ead6798ad587896f211c5570b56907dd4a5cfb
checked=e2b2cafa42eda876f6386dbc84a6557850f72e70
tools=f51d707bbd947a61c25184b58be283e3b39f0c85
git show "${tools}:scripts/compare_request_recovery.sh"
bash scripts/compare_request_recovery.sh "$verified^" "$checked" --groups 510
bash scripts/compare_request_recovery.sh "$verified^" "$checked" --groups 510 --reverse
bash scripts/check_install.sh
```
