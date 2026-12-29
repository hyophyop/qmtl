# Reading the first sequence and receipt interval

In the two-market example from [M45 · #2243](https://github.com/hyophyop/qmtl/issues/2243), the summary shows sequence **41** and the first valid decision shows sequence **501**. They describe different rows of the same run. Read the [summary contract](../contracts/strategy_authoring.md#summary-observations) alongside the [independent examples](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/summary_observations.json).

## Which event triggered the decision?

Call `summary()` on a handle from [Getting started](../getting_started.md). To compare it with another read, [reopen the same run](run_reference.md). Evaluation and simulation both produced these results for `pair`.

| Question | Evidence | Fields |
| --- | --- | --- |
| What did the caller request and what did the planner select? | The caller requested automatic placement. The planner picked local execution. | `requested="auto"`, `placement="local"` |
| When did the strategy first try to decide? | Row 1 brings a quote for X. The strategy is still waiting for Y. | `seq=41`, `intent="unavailable"` |
| When was the first valid decision? | A quote for Y on row 2 triggered a bid for one lot of X at four ticks. | `first_decision.row=2`, `event.seq=501`, `market="X"` |
| When did the input arrive? | The first receipt was at 0ms. The last event occurred at 9ms, arrived at 11ms and applied at 12ms. | `interval_ms=[0,11]` |

Changing only the first sequence to 70,000 passed the earlier Rust reader even in the current format. Python rejected this edit but counted a string `"X"` in place of the positions list `[["X",41]]` as preparation on row 1. Both now return `invalid_response`. Changing just `requested` to `local` on an automatic request also fails. A lookup by request ID alone checks whether the plan could have followed that request.

- After the unconfirmed bar in `closed` the interval is `[0,0]` and there has been no attempt. A target on row 2 can still leave a [command on hold](first_result.md) for lack of a quote.
- The explicit timer at row 5 in `late` moves the end to 100ms. Row 6 arrives at 101ms. Automatic expiry on row 7 at 110ms leaves the end at 101ms. The next quote moves it to 111ms.
- The first decision in `window` observed a high of 11 ticks and a low of 3. The summary matches the recorded width of 8 ticks. A response check does not recalculate width from the source bars. Detecting consistent edits to the source requires [independent evidence](run_rows.md).

## Refusals and recovery

We read five recordings in evaluation and simulation. After copying the [recorded results](https://github.com/hyophyop/qmtl/tree/next/verification/m45-summary-observations), we altered one claim per reply on a read-only peer. We applied 23 edits to full results and five to prefixes in both the current format and the earlier format with all four extension fields removed. Each row shows the outcome for **one** synchronous or asynchronous reader. Both modes of each language agreed.

| Reader | Accepted of 56 current | Accepted of 56 earlier | Response errors of 112 |
| --- | ---: | ---: | ---: |
| Previous Python | 20 | 54 | 38 |
| Previous Rust | 52 | 54 | 6 |
| Each updated SDK | 0 | 0 | 112 |

- The version comparison verified 60 successful full or partial results. With ten handle acquisitions each path made 182 lookups. Including one health check, request bodies totaled 10,207B and response bodies totaled 2,793,224B. Transfer sizes stayed the same.
- For the installed packages we injected 20 additional contradictions on reopen and while waiting for reconciliation. Each path refused 132 replies. It also opened ten valid handles, read 30 earlier or partial reports and read the ten original runs again. The 182 lookups plus health check sent 10,207B and received 2,776,308B in bodies. Refusals caused zero resumes, resubmissions or trades.
- We also ran the original summary functions from [M15](https://github.com/hyophyop/qmtl/pull/2187) and [M27](https://github.com/hyophyop/qmtl/pull/2214) in separate processes. Across 20 prefixes of current receipts and rows, `input_ready` differed from today's result in four and two cases respectively. For each version and reader, 50 successful reads preserved the complete historical summaries and 20 interval edits failed. We did not open a historical database. See the [separate backup and migration test](product.md).
- Python reuses the session's checks of evaluation and simulation rows. The campaign keeps its own journal checks. We tested the first and simplified versions on 16,748 cases including missing fields, type changes and boundary values. Both accepted 976 cases including originals and produced identical decisions in order.

## Validation cost and transfer sizes

We compared builds on 29 December 2026 on a shared Mac (Darwin 25.5.0, arm64) with Python 3.11.18 and release-mode Rust. Paired reads alternated the previous and updated versions on the same responses. For round trips and Python validation we excluded 12 warm-up pairs and included the run ID check, a log write and flush, and instrumentation. We also checked that the new version rejected an edit to requested placement alone.

| Input | Rows | Observation | Request and response bodies B | Python HTTP total B |
| --- | ---: | --- | ---: | ---: |
| `amount` | 13 | Four simulated commands | 56 · 10,703 | 11,110 |
| `pair` | 10 | Three hypothetical commands, original interval `[0,9]` for timing | 56 · 8,103 | 8,509 |
| `window` | 96 | 512 closed bars, 96 quotes and one hypothetical command | 56 · 67,915 | 68,322 |
| `review` | 6 | Separate campaign review | 56 · 11,422 | 11,829 |

Transfers were unchanged. Python validation used 4,096 pairs on a decoded response. Python round trips used 192 pairs against the same local paper server. The table shows the rebuilt run with the starting order reversed (`python-fresh-r`). Arrows compare the previous and updated values in that run. Totals sum the timed samples within each phase.

| Check | Input | Median ms | p99 ms | Total ms |
| --- | --- | ---: | ---: | ---: |
| Python validation | amount | 0.0980 → 0.0879 | 0.3413 → 0.2836 | 470.94 → 399.49 |
| Python validation | pair | 0.0621 → 0.0585 | 0.1092 → 0.0909 | 267.78 → 248.67 |
| Python validation | window | 0.3017 → 0.2893 | 0.4877 → 0.4705 | 1274.60 → 1228.01 |
| Python validation | review | 0.0430 → 0.0435 | 0.1191 → 0.0997 | 189.05 → 192.07 |
| Python round trip | amount | 5.0826 → 5.3694 | 20.4859 → 19.2606 | 1201.14 → 1205.82 |
| Python round trip | pair | 3.6292 → 3.6220 | 12.6276 → 11.2192 | 821.06 → 795.28 |
| Python round trip | window | 8.5043 → 8.5016 | 24.9303 → 30.6492 | 1987.10 → 2028.29 |
| Python round trip | review | 4.8115 → 4.8396 | 16.4563 → 12.4621 | 1074.32 → 1037.62 |

The first version raised the validation median for all four inputs. After simplification the median fell by 10.2–10.3% for `amount`, 5.6–5.8% for `pair` and 4.1–4.3% for `window` across four runs. It rose by 0.29–0.50µs for `review`. On `window` the validation p99 fell and the maximum rose in all four runs. Server round trips moved in both directions.

## Rust summary checks and round trips

After the first simplification the HTTP p99 on `window` rose by 5.9–88.1% in all four runs of 384 pairs. We measured the summary check separately, stopped searching once the first usable quote was found, and read just the two endpoint timestamps from validated rows. The checks on intermediate events remain in place.

- `component` and `component-rebuilt` ran five versions in one process, rotating and reversing their order for 5,000 checks per input and order after 25 warm-ups. We timed summary validation of an already decoded valid reply, log writes and flushes, and instrumentation. Network traffic in this phase was 0B.
- For `window` the first run's median was 26.42µs previously, 29.08µs in the first version, 26.33µs after simplification, 22.83µs after shortening the quote search, and 21.00µs with both changes. Across four runs the two changes together reduced the median by 19.8–21.0% and p99 by 6.7–19.2% relative to the previous version. The shorter review case had a higher median.
- The final round trips used 1,536 pairs per run with a local read-only peer serving fixed replies. For 96 rows the median fell in 5 of six runs, p99 in 4 and total time in 5. The p99 changes ranged from −13.3% to +32.5%. The table shows the reverse run of the last build. The server workload differs from the Python round trips. Neither SDK experiment establishes venue latency or a strategy deadline guarantee.

| Rust round trip | Rows | Median ms | p99 ms | Total ms |
| --- | ---: | ---: | ---: | ---: |
| `amount` | 13 | 0.7399 → 0.7370 | 0.9893 → 0.9718 | 1168.61 → 1145.34 |
| `pair` | 10 | 0.6810 → 0.6843 | 1.6945 → 1.4588 | 1128.02 → 1112.45 |
| `window` | 96 | 2.0118 → 2.0107 | 5.3790 → 4.8215 | 3390.08 → 3342.91 |
| `review` | 6 | 0.6497 → 0.6505 | 1.0702 → 1.1091 | 1024.89 → 1029.23 |

## Reproduction

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and a checkout with full Git history. The [comparison script](https://github.com/hyophyop/qmtl/blob/next/scripts/reproduce_summary_observations.sh) extracts pinned commits into a temporary folder and builds the earlier server and the SDK versions. The first and last lines of standard output give the results directory. Compare classifications and decision order on the read-only replay. Measure timings afresh.

```sh
bash scripts/reproduce_summary_observations.sh
uv run --locked python -m pytest -q tests/test_summary_observations_contract.py tests/scripts/test_summary_observations_evidence.py
bash scripts/check_install.sh
```

Compare the four `summary_observations` lines from the installed checks with `installed.jsonl`. `initial` is the first version, `checked` removes redundant checks, and `selected` reads just the two endpoint times again in Rust. `fresh` and `rebuilt` mark separate builds. `-r` and `reverse` switch the starting order.

The `selected`, `helper` and `rebuilt` Rust round trips use three separate builds of the same SDK. The two builds after `0ce3d505` (`f898059b` and `6f493e80`) change only the verification tools. The reproduction command uses the last set of tools.
