# Reopen after changing sessions and languages

A [run reference](../contracts/strategy_authoring.md) identifies an accepted receipt. It outlives the process that held the [original handle](accepted_run.md). Use [request recovery](request_recovery.md) when the receipt has yet to arrive.

## Installed behavior

The [independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_reference.json) include a receipt with non-ASCII text and 13 malformed strings. Python and Rust produced the same text. They rejected malformed input before a read. These checks switched between synchronous and asynchronous callers in both languages on a temporary recording world.

| Condition | Observation |
| --- | --- |
| Read after accepting `q7` from a separate profile and session | Four paths returned the same 105 B reference. Other sessions used the Rust result. |
| Restart the gateway | The original remained accepted. A changed digest returned `recovery_required`. |
| Restore to before acceptance | The original returned `not_found`. |
| Accept the same request and plan as a new run | The old reference still returned `not_found`. A new ID with the old digest returned `recovery_required`. Only the new reference identified the accepted run. |
| Revoke read access | An absent run, a changed digest and an intact reference all returned `read_revoked`. |
| Resume explicitly | Reads alone created zero jobs, rows, commands or extra withdrawals. After access was restored, asynchronous Rust resumed the new reference. All four paths then read `reconciled`. |

The reader profile gained no request files. A separate Python client wheel (72,125 B) checked two submissions, request lookup, resume, six aligned rows and five valid decisions. That separate check used existing handles.

## Issuing references and reading a run

In the [raw results](https://github.com/hyophyop/qmtl/tree/next/verification/m31-run-reference), `final` used serial requests on the same local server on macOS arm64 with Python 3.11.18. Each row rotated three alternatives through six permutations for 12 warm-up groups and 1,020 recorded groups. Offline checks used 8,160 recorded groups. The second pass reversed the order. Timings include checking the response, logging, flush and instrumentation. Receipt, summary and HTTP size checks ran separately.

| Pass | Rows | Request | Reopen | Held handle | Re-encode | Reuse bytes | Parse |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 6 | 2.992 / 6.554 | 2.822 / 7.016 | 2.800 / 6.714 | 22.708 / 51.958 | 7.333 / 13.333 | 6.542 / 14.042 |
| 1 | 96 | 8.386 / 13.681 | 7.598 / 12.285 | 7.579 / 12.059 | 24.084 / 38.958 | 6.666 / 9.000 | 5.875 / 8.459 |
| 2 | 6 | 2.636 / 6.308 | 2.506 / 6.534 | 2.487 / 6.085 | 21.042 / 47.000 | 6.417 / 10.875 | 5.708 / 10.333 |
| 2 | 96 | 8.570 / 15.759 | 7.774 / 13.357 | 7.727 / 13.045 | 24.292 / 40.000 | 6.750 / 10.333 | 6.000 / 9.875 |

Cells report p50 / p99. The first three columns include one HTTP round trip (ms). The last three measure local work (µs). Reusing canonical bytes already held by the handle reduced issuance time in all four cases. Reopening by reference reduced the median compared with request lookup. Its p99 rose at six rows and fell at 96 rows. One-minute load averages at completion ranged from 10.8 to 15.7.

- Request lookup also checks a local file of 1,466 B or 51,887 B. Both references were 105 B. Full receipts were 873 B or 1,004 B. The client still checked each returned receipt.
- HTTP round trips fell from 7,004 to 6,942 B at six rows and from 68,388 to 68,322 B at 96 rows. Reopening and using an existing handle transferred the same bytes.
- `initial` and `paired` each contain two passes of 510 groups. Median issuance times of 20.834–24.166 µs in the first two passes exposed repeated serialization. We paired both methods on the same input and rebuilt the installed runtime for `final`. We skipped venue and host measurements and sent no live orders.

Follow the [development setup](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and run the following commands.

```sh
api=820ee7d9d70eb57f7a7559764718205bf1ff4327
checks=af1e465b954fee20fc9540e50461963152ae0439
probe=957149f70aead1adab11a9be1315a1070197123e
optimized=c67cdf9d4928a7a560b7bba572d01dbd27f4966f
git show "${api}:python/qmtl/run_reference.py"
git show "${checks}:scripts/installed_run_reference.py"
git show "${probe}:scripts/run_reference_probe.py"
git worktree add --detach ../qmtl-reopen "$optimized"
cd ../qmtl-reopen
bash scripts/check_install.sh
tmp=$(mktemp -d)
uv run --locked python scripts/build_research_wheel.py --out "$tmp/artifacts"
uv venv --python 3.11 "$tmp/env"
uv pip install --python "$tmp/env/bin/python" --no-index "$tmp"/artifacts/*.whl
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.run_reference_probe --tools "$tmp/env/bin" --groups 1020
uv run --locked python -m scripts.run_reference_probe --tools "$tmp/env/bin" --groups 1020 --reverse
```
