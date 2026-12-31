# B1 from approval to stop and reconciliation

After checking acceptance and handoff in the [first two DAGs](../getting_started.md), run the [paper exercise](../contracts/core_loop.md) in the same installation. Authors inspect decisions and candidate selection. Operators control approval and stopping. Neither role can trade.

## Review the evaluation as an author

Start in the repository after installing the research wheel from [Getting started](../getting_started.md). Keep the absolute path of the new temporary directory. The examples return one line of JSON per command.

```sh
umask 077
root=$(mktemp -d /tmp/qmtl.XXXXXXXX)
echo "$root"
uv run --locked python -m scripts.campaign_trial prepare "$root/data"
.qmtl-sdk/bin/python examples/python/campaign.py local "$root/project" "$root/control" "$root/data" | tee "$root/author.jsonl"
```

To use Rust, prepare the data as above and use the following command for the last line. Give each language its own fresh directory for a comparison.

```sh
cargo run --locked --manifest-path rust/qmtl-sdk/Cargo.toml --example campaign -- local "$root/project" "$root/control" "$root/data" | tee "$root/author.jsonl"
```

Check `ready.available` and the build in the first reply, then enter the following lines in order. For a running [external service](services.md), use `connect PROFILE DATA` in place of `local PROJECT CONTROL DATA` with either example. The operator supplies `--control` to `serve` and runs review commands only on that machine.

```text
submit A
submit warm
submit B
submit C
submit limit
submit host
lookup A
```

`A` uses 20 B1 quotes and one opening lot. `progress.history` includes one supplemental bar out of 60. `progress.simulation` assumes order O8 and fill F8. The `candidate` has empty `orders`. `warm` is a fresh request with the same input and a prepared executor. `B` uses a separate worker and its own holdings. `C` replays history only through 50ms. `limit` and `host` are held for requesting 5ms and host loss recovery respectively.

## Approve and activate as an operator

Open another shell at the repository and set `root` to the absolute path printed earlier. Keep the socket in the owner-only directory as it also allows fault injection. Two shells on one host cannot establish that the users are distinct people. After checking the `lookup A` reply, prepare the request file in the operator shell.

```sh
umask 077
tail -1 "$root/author.jsonl" > "$root/request.json"
.qmtl-sdk/bin/python examples/python/review_form.py "$root/request.json" approve_A approve --account desk --maximum 2 --seconds 300 > "$root/approval.json"
cat "$root/approval.json"
```

Check `receipt.run`, the input, graph, build, policy and account in `progress.binding`, `proof` and `decision.revision`. This approves A in `desk` for two lots for 300 seconds from file creation. Apply once after checking these terms.

```sh
.qmtl-sdk/bin/qmtl-runtime review --control "$root/control" --file "$root/approval.json"
```

Enter `lookup A` in the author shell. At `approved` prepare activation against the new version in the operator shell.

```sh
tail -1 "$root/author.jsonl" > "$root/approved.json"
.qmtl-sdk/bin/python examples/python/review_form.py "$root/approved.json" activate_A activate > "$root/activation.json"
cat "$root/activation.json"
```

Apply after checking the run and version. If either reply is lost, retry the original file unchanged. Reusing an ID with a different expiry or target creates a conflict.

```sh
.qmtl-sdk/bin/qmtl-runtime review --control "$root/control" --file "$root/activation.json"
```

In the author shell check `committed` and an empty order list with `lookup A`. Use `resume A` then `trace A` to check application, reconciliation and recording. Repeat for B starting at `lookup B` with fresh IDs and files. `close` ends the client. For a stop, use a fresh lookup and ID with `stop --scope strategy` in place of `approve --account desk --maximum 2 --seconds 300`. Apply in the same way. For `account` or `world` scope, check `resume` and `trace` for each affected run.

| Observation | Interpretation and next action |
| --- | --- |
| `missing_history` · `evaluation_failed` | Check bar times, versions, gaps and the first unready event. Evaluate corrected input with a new ID. |
| `unqualified` | Check build, mode, feed, market, account sharing, rules, interval, burst and fault scope in `support.scope`. Current action measurements are empty. Use the historical dispatch results in `support.reference` and retest according to `revalidate`. |
| `recheck_required` | Restore the same storage and use `resume` to check replay and reconciliation. The operator applies `recheck` from a fresh lookup. The author runs `resume` again. A changed account, validity, authority or build needs new review. |
| No application time in `stops` | Keep new recording blocked and restore unresponsive executors. Preserve open reservations and holdings. If only O8 was recorded, link a late `notice --notice F8` to its original run. If notice names overlap, specify the original request as in `notice --notice F8 --target O8`. See the [notice identity rules](../contracts/core_loop.md). |

### Prepare a separate observation

Save the latest lookup for this run as `latest.json`. Supply the independently observed [scope](../contracts/core_loop.md) in `observation.json`. To exercise a gap, advance `cut` and put the 22 observed coordinates in `scope`. Set `continuous` to false and `qualified`, `ledger` and `authority` to true. Copying approved values over observed differences would hide changes.

```sh
.qmtl-sdk/bin/python examples/python/review_form.py "$root/latest.json" evidence_A tick --observation "$root/observation.json" > "$root/tick.json"
```

This only writes a file. Once the operator has reviewed and applied `tick.json` to World, look up the run again and inspect `trace.events` and `state`. A reservation survives a `gap`. The [limit check](../architecture/execution.md) is a read without a request ID. Asking whether `attempt=["reduce","O8",1]` is allowed at the same run, proof and revision records no cancellation or fill.

## Two ledgers for the same graph

Select a language, mode and scenario in `trials` in the [raw archive](https://github.com/hyophyop/qmtl/tree/next/verification/m6-campaign). Link each run ID and evidence fingerprint in `reports` to `world.members` and `world.links`. Order and fill IDs are unique within a run. Columns follow `world.summary` in USD cents.

| Scenario | Recorded | Fills | Reserved | Cash | Lots | Fees | Net | NAV |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Normal | 2 | 2 | 0 | 99,180 | 4 | 20 | −20 | 100,780 |
| Delay and revocation | 1 | 1 | 0 | 99,590 | 3 | 10 | −10 | 100,790 |

For B we delayed only the application of Q60 to 51ms after receipt. The [time rule](../architecture/time.md) changes decision 22 from Q60 to automatic expiry of Q59. Full and incremental results agree for each history. B stopped after application and reconciliation but before first recording, leaving only its opening lot. This stop accounts for the 10 cents saved in fees. The effect of delay alone is unidentified.

Keep the other trials separate by inputs and accounting units. Save a dictionary from the [operator examples](https://github.com/hyophyop/qmtl/blob/next/scripts/portfolio_cases.py) as JSON and run the same `review` command.

- `preview("book")` runs the [ledger exercise](../architecture/portfolio.md). Realized 400 plus unrealized 600 less fees 100 gives 900, matching A 640, B 280 and common −20. The deposit of 10,000 is separate. `preview("rebalance")` preserves the reservation of four and a subsequent one-lot fill when the limit drops from six to three. Two lots only become available after cancellation is confirmed.
- Import the two batches from `statement_requests()` in order and run `inspect_statement()` after each. Cumulative receipts go from 15 to 17 and distinct records from 13 to 15. Correction J1 by `ops` resolves the one-cent fee and payable differences. One reserved lot for unknown U0 and one unassigned lot remain. The synthetic statement supplies no paper capital.
- `preview("contribution")` runs a [separate fixed-offer comparison](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/contribution.json) assuming fills at offered prices and quantities within deadline. Each marginal value subtracts the result without that strategy from the included result.

| Strategy | Alone | Attributed | Marginal, cash held | Marginal, reassigned |
| --- | ---: | ---: | ---: | ---: |
| A | 1,500 | 500 | 500 | 500 |
| B | 720 | 720 | 720 | −280 |

Including both yields net income of 1,220, maximum drawdown of 660 and one capital shortfall of four lots. Excluding B and reassigning to A gives net income of 1,500 and drawdown of 1,260. Keep automatic reallocation on hold as both profit and risk increased. The estimated 230 missed through lateness enters no ledger. Actual fill probability and market impact are unidentified.

## Time to first judgment

One normal run per combination used installed build `186a18fe9c49` at `9b6a62c2` on macOS arm64, GHC 9.14.1, Python 3.11.18 and Rust 1.100.1 during full verification. All values are ms. Declaration, ready and submission measure from the start of client declaration. Data, executable and first judgment measure from submission of A. Warm judgment measures from submission of `warm`. Actual prefix execution through Q41 identified the first valid decision.

| SDK | Mode | Declare | Ready | Submit | Data | Executable | First | Warm |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust | distributed | 12.405 | 171.367 | 171.739 | 30.340 | 30.345 | 32.013 | 91.870 |
| Rust | pseudo-distributed | 9.547 | 14831.047 | 14832.040 | 23.423 | 23.425 | 24.578 | 9.949 |
| Python | distributed | 3.125 | 23.587 | 24.917 | 72.480 | 72.481 | 72.936 | 38.012 |
| Python | pseudo-distributed | 3.765 | 12523.701 | 12524.116 | 17.663 | 17.667 | 20.339 | 5.604 |

Local runs include service startup. External runs connect to running services. Declaration, readiness and round trip use monotonic clocks. Event correlation uses one host clock. Times exclude typing and installation. Some `warm` requests took longer. This is neither a controlled speed comparison nor evidence for a 50ms deadline.

## Decisions on design hypotheses

| [Comparison](../design/README.md) | Evidence and scope |
| --- | --- |
| Automatic sharing | For identical histories independent LL and shared II agree. Range calculations drop from 2 to 1 and spread from 42 to 22. Each consumer computes private holdings. Exclude delayed B and historical C. Hold automatic switching. |
| Plan search | Among 72 [cost trials](latency.md), none of the 36 switch candidates saved cost after preparation and search. Reduced search cannot guarantee the exhaustive optimum. |
| Language and proof | [D3 checks](progress.md) caught boundary errors. We also checked monotonicity and conservation for fixed-order attribution. Test the specification and external observations with independent counterexamples. |
| Execution plan | We compared full and incremental B1 results and recovery. Separate [action deadlines](latency.md) from the [current request](../contracts/core_loop.md). Hold both 5ms and host loss requests. |
| Reservations | The [delegation trials](latency.md) found workload-dependent extra requests and idle capacity. This exercise uses a central ledger with limit 12. Reject six more when seven are in use and retain two obligations after the stop takes effect. |
| Orders and attribution | We replayed [partial revocation and additional fills](../architecture/portfolio.md). Keep separate orders. Actual priority of combined orders and crash recovery of both sides of internal offsets remain unverified. |

## Reproduce the checks

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and set `QMTL_QUESTDB_JAR` to the absolute path of the installed JAR. The first command checks the archived inputs, decisions, ledger and summary. The next two run normal and incident scenarios in all four combinations on a fresh installation and check the new archive.

```sh
uv run --locked python -m scripts.campaign_trial verify verification/m6-campaign
out=$(mktemp -d /tmp/qmtl.XXXXXXXX)
bash scripts/check_install.sh --campaign-only "$out/evidence"
uv run --locked python -m scripts.campaign_trial verify "$out/evidence"
```

Check the [service trials](services.md) alongside this result. The external service in this trial uses TLS on the same host. We sent zero external orders. Venue effect, actual fills, separate physical host loss and operational authorization remain unverified.
