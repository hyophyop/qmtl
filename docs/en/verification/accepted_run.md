# Reading and resuming the run on a receipt

[Receipt rules](../contracts/strategy_authoring.md) · [Independent recovery cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/accepted_run.json) · [M30 #2211](https://github.com/hyophyop/qmtl/issues/2211)

## Two runs with the same request ID

We copied a project before it accepted `q7`. After the original service accepted a simulation on `day1@7`, we started the earlier copy at the same address with the same project and subject. It accepted the same plan and request ID with a different run ID.

The earlier installed SDK reported `invalid_response` on both status and resume from the old handle. Reading status left the replacement untouched. **Resume advanced it from `accepted` to `reconciled` before the client rejected the response.** The example had no simulated commands. Counting commands alone would miss the transition.

## Transitions observed by four clients

We installed a wheel and a crate in a separate directory and kept synchronous and asynchronous Python and Rust handles open. Reads cover `status`, `result`, `trace` and `wait`. Each resume was explicit.

| Condition | Reads | Resume reply | Final stage on the service |
| --- | --- | --- | --- |
| Restart after acceptance | Accepted | Reconciled | Original reconciled |
| Restore before acceptance | `not_found` | `not_found` | Absent |
| New acceptance of the same ID and plan | `not_found` | `not_found` | Replacement accepted |
| Revoke read access after replacement | `read_revoked` | `read_revoked` | Replacement accepted |
| Truncate response after original resumes | Accepted | `outcome_unknown` with original request ID | Original reconciled |

The restored gateway ledger held just the replacement. The counts of paper jobs, frames and commands were all zero. There was no extra withdrawal or pending simulation job. After access was restored, resuming with the new handle reconciled the run. The gateway received each of the four interrupted resumes exactly once. For a first lookup by request ID from another device see [recovering an unconfirmed request](request_recovery.md).

## Rechecking the same receipt

In the [raw files](https://github.com/hyophyop/qmtl/tree/next/verification/m30-accepted-run), `final` uses macOS arm64, Python 3.11.18, two local installs and a common kernel. At 6 and 96 rows we cycled through all six orders of the three variants, warming up for 12 groups and recording 1,020 groups. We reversed the order in round 2. Each interval starts with request construction and includes receipt and result checks, checking the run ID and writing and flushing a temporary log. A separate instrumented request counted HTTP headers and bodies in both directions, excluding TCP and TLS overhead.

- **Request ID** reproduces the earlier lookup and checks the original receipt after the response.
- **Run ID and scope** addresses the run on the old server, which also returns the scope needed for initial recovery.
- **Run ID** addresses the run on the new server. The SDK reuses the checked graph only for a receipt identical to the previously checked one.

Each path makes one HTTP request. The 6-row totals were 7,004 / 7,027 / 6,942B, the 96-row totals 68,388 / 68,407 / 68,322B. Dropping 85B of redundant scope offset the longer run ID, saving 62B and 66B overall.

| Round | Rows | Request ID | Run ID and scope | Run ID | SDK recompute | SDK reuse |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 6 | 5.670 / 37.337 | 5.657 / 36.277 | 5.669 / 35.035 | 49.041 / 263.625 | 36.125 / 185.334 |
| 1 | 96 | 13.965 / 46.496 | 13.805 / 48.296 | 14.027 / 44.892 | 75.917 / 401.542 | 59.958 / 344.583 |
| 2 | 6 | 4.500 / 15.510 | 4.469 / 17.222 | 4.621 / 15.283 | 48.084 / 150.000 | 35.375 / 93.959 |
| 2 | 96 | 12.276 / 34.351 | 12.196 / 33.581 | 12.506 / 32.254 | 77.375 / 450.750 | 60.791 / 308.042 |

Cells show p50 / p99. The first three measurements cover complete requests in ms. The last two cover SDK validation and logging on one decoded response in µs. Recomputing parses the old receipt and derives the graph again. Reuse skips this work only for equivalent canonical bytes. This distinguishes `1` from `true` even though Python considers them equal.

SDK checks and end-to-end p99 fell against the request-ID path in both final rounds. End-to-end p50 rose in three of four comparisons. The one-minute load average was 23.6–30.8 at the end of the runs. We retained earlier attempts. `pilot` predates graph reuse. `reused` and `build` cover its introduction and rebuilding both installations, each with 510 groups. `validators` separates SDK cost over 1,020 groups. The first six-row p99 increased from 13.588 to 17.096ms. Performance varied with load and order. The measurements establish neither a consistent speedup nor venue latency. We omitted external measurements and real orders.

In the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md), compare the parent of the first change against the revision with the checks.

```sh
accepted=8a2d4c75bc674d7e91556c9756afd9ca193dfa8b
probe=86c271e1732997d46d46765fdfbe553ebdbf84e2
validated=37e04608dd76d08f465ad68caf8320c9d76e7914
checks=1a705fc84093ae40760d810bb8d7e837fc87fbec
git show "${probe}:scripts/request_recovery_probe.py"
git show "${validated}:python/qmtl/world.py"
git worktree add --detach ../qmtl-accepted "$checks"
cd ../qmtl-accepted
bash scripts/compare_request_recovery.sh "$accepted^" "$checks" --handles --groups 1020
bash scripts/compare_request_recovery.sh "$accepted^" "$checks" --handles --groups 1020 --reverse
bash scripts/check_install.sh
```
