# Exchange strategies on clients without a runtime

We checked the four [strategy authoring scenarios](../contracts/strategy_authoring.md) against installed packages. Can a Python client connect to an existing world without locally installing the recorder and runtime? While checking [#2204](https://github.com/hyophyop/qmtl/issues/2204) we found an import of a runtime module when reading a comparison response from this package. The installation test now exercises submission and reading across both SDKs.

## Continue in another language on the same world

In the [raw results](https://github.com/hyophyop/qmtl/tree/next/verification/m32-portable-authoring), `installed` contains two passes with ledger checks. The clients connected to an existing gateway outside the checkout. Python ran with `-I` in an environment containing only the client wheel. Rust used binaries built from the packaged crate. The runtime ran in a separate environment. Its processes were the same before and after the test.

1. Both languages read the first six [independent refusal cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_authoring.json) and six [additional composition boundaries](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/composition.json). Both matched the expected code and first site for errors in units, timing, authorization and state. The original files were unchanged. The world rejected the last unregistered operation with `no_artifact` at `edge`. Across 26 refusals, receipts, jobs, rows and commands each increased by zero.
2. Python requested a simulation of a confirmation rule exported by Rust. It paused at acceptance. Asynchronous Rust looked up the request, reopened it by reference and observed `accepted`. After explicitly resuming, it reopened the reference and observed `reconciled`.
3. A fresh Python session checked the receipt of the same run. The first strategy had five valid decisions over six rows on `day1`. The first row on `gap` lacked `closed.minute` ending at −1,740,000 ms. A separate evaluation of the confirmation rule matched the six simulation rows and final state. Two hypothetical commands matched two simulated commands. Python and Rust found no first difference in decisions, private state, commands or event ordering.
4. Read-only checks of the gateway and DAG ledgers found four more receipts, four more jobs, 24 additional rows and two simulated commands. Further reads and reopens created no new run. There were zero live orders.

## Evidence for the four scenarios

| User action | Related checks | Scope |
| --- | --- | --- |
| Inspect the first strategy and its first hold | [First submission](world_submission.md), [first decision and holds](first_result.md) | The example receives request IDs automatically. Separate test tools inject faults and control the services. |
| Read and edit a strategy in the other SDK | [Exchange](composition.md), [event changes](event_rules.md), [state edits](state_edit.md), [operation registration](operations.md) | Checks cover declared units, timing and supported operation shapes. Composable private state in this revision is boolean. |
| Distinguish replay, simulation and world review | [First divergence](trace_comparison.md), [feature sites](feature_sites.md), [two-market review and workload](market_review.md) | Separate tests cover review permissions and deadlines. Under bursts some obligations exceeded 5 ms even though the backlog drained. |
| Confirm the same run after a lost reply | [Request recovery](request_recovery.md), [receipts](accepted_run.md), [references](run_reference.md), [outstanding obligations](campaign.md) | We distinguish a retry, a replacement, read revocation and remaining obligations. Live account orders and external measurements were skipped. |

## Cost of checking the installed client

`paired` contains two passes on macOS arm64 with Python 3.11.18. A 72,125 B wheel read the same 12 files (5,160 B). Each pass warmed up with two pairs, then alternated order over 16 pairs. Timing covers Python startup, reading, decoding errors, checking independent expectations, logging and flush. It excludes installation time.

| Pass | Per file, median / maximum (ms) | Together, median / maximum (ms) |
| --- | --- | --- |
| 1 | 1,024.604 / 1,114.541 | 83.958 / 92.321 |
| 2 | 1,014.413 / 1,092.380 | 84.169 / 101.663 |

Using an ordered list of pairs for the 12 individual error objects reduced standard output from 524 B to 369 B. Both paths read offline files. These measurements cannot estimate strategy throughput or network latency.

Follow the [development setup](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and run the following commands.

```sh
interop=4a0d3be1304bccccba8e97191e15c053893d0c26
ledger=9a3690b1c90c68bf02a0004545bdc21e0e62c587
probe=50450937d17b1d50bc28e02978a41afc4958bcbc
git show "${interop}:scripts/installed_portable.py"
git show "${ledger}:scripts/portable_authoring_checks.py"
git worktree add --detach ../qmtl-portable "$probe"
cd ../qmtl-portable
uv run --locked python -m scripts.portable_probe
bash scripts/check_install.sh
```
