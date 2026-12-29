# Why a finished run can still have an unconfirmed net

In the [two-market review](market_review.md), a run finished recording with one lot still reserved for a bid. The account ledger showed a net of 290. The **confirmed net of this run was `null`**. A reservation by another strategy in the same account can also delay confirmation until reconciliation.

[M46 · #2246](https://github.com/hyophyop/qmtl/issues/2246) checks the [campaign summary contract](../contracts/strategy_authoring.md#recording-summary) in the synchronous and asynchronous Python and Rust SDKs. The [independent inputs and expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_summary.json) separate a fill across two markets from a cancellation in a single market.

## Which observation am I reading?

Read `summary()["recording"]` on a handle from the recording-only world. The handle preserves the observation it received. When other records enter the account, [reopen the same run](run_reference.md) for a fresh summary.

| Observation | Simulated commands / fills | Recorded fills | Cancel requests / confirmations | Account reserved | Confirmed net |
| --- | ---: | ---: | ---: | ---: | ---: |
| `missing` insufficient history | — / — | 0 | 0 / 0 | 0 | — |
| `empty` simulation without commands | 0 / 0 | 0 | 0 / 0 | 0 | — |
| `draft` before approval | 3 / 1 | 0 | 0 / 0 | 0 | — |
| `active` just activated | 3 / 1 | 0 | 0 / 0 | 0 | — |
| `first` first bid recorded | 3 / 1 | 0 | 0 / 0 | 1 | — |
| `pending` recording complete | 3 / 1 | 1 | 0 / 0 | 1 | — |
| `closed` separate run with the first seven rows | 2 / 1 | 1 | 0 / 0 | 0 | 90 |
| `sibling` second slot before approval in the same account | 2 / 0 | 0 | 0 / 0 | 0 | — |
| `shared` first slot after the second slot bids | 2 / 1 | 1 | 0 / 0 | 1 | — |
| `zero` cancellation confirmed for the second slot | 2 / 0 | 0 | 1 / 1 | 0 | 0 |
| `settled` fresh read of the first slot | 2 / 1 | 1 | 0 / 0 | 0 | 90 |
| `loss` separate run marked one tick lower | 2 / 0 | 0 | 1 / 1 | 0 | −100 |
| `cancel` awaiting cancellation | 2 / 0 | 0 | 1 / 0 | 1 | — |

A dash means `null`. The fourteenth input, `evaluation`, has no campaign summary. We did not measure venue responses, the effect of excluding a strategy or live account returns.

- The first run received `F8` twice after amending `O8`. Both notices identify the same order and fill, so we count one fill. The later `O10` still has a reservation.
- With seven rows the opening lot appreciated by 100. Subtracting the fee of 10 gives the first slot a net of 90. A reservation in the second slot suspends confirmation for the first slot too. After cancellation the account net is 90, the first slot gets 90 and the second gets 0.
- When the mark falls from 5 to 4, the opening lot loses 100 even without a new fill. The net in this example is −100.

## Which replies were refused?

Before this change, all four readers displayed 7 when we changed the recorded fill count from 0 to 7 before approval. The simulation had one fill and the ledger had none. Readers now check simulated commands against input rows, notices against earlier orders and reservations and slot owners against the account in the same reply. They do not replicate the ledger or trade on the response.

| Read-only replay per reader | Before | After |
| --- | --- | --- |
| Current and earlier summaries and original runs after errors | 55 preserved | 55 preserved |
| 99 conflicting summaries or records and 28 errors on reopen or wait | 126 displayed, 1 timeout | All 127 returned `invalid_response` |
| 40 additional record changes and the same 28 errors again | 67 displayed, 1 timeout | All 68 returned `invalid_response` |

Of the 99 conflicts, 50 used the current format and 49 used the earlier one. The earlier format allows the entire `recording` field to be absent. Each reader recovered 14 original runs. The operator approved and activated recordings only while creating the observations. The read-only comparison made no submissions, resumptions or trades. It cannot detect a consistent forgery of all evidence from a service.

We also [replayed historical summaries](https://github.com/hyophyop/qmtl/blob/next/scripts/recording_summary_history.py). The original [M15](https://github.com/hyophyop/qmtl/commit/6ff6b5353fd2c590c8daca306b6e653275a3e7ee) and [M27](https://github.com/hyophyop/qmtl/commit/784ef47d29c119b2d7243da1e637511d3ca72aaf) summary functions ran on 14 current receipts and progress reports. M15 produced no `recording` field and M27 produced 13. Per version each reader preserved 28 original summaries and refused 28 altered replies. We did not run the full historical servers.

### Restart and stop the same run

The [installed restart check](https://github.com/hyophyop/qmtl/blob/next/scripts/installed_recording_restarts.py) restarted the DAG service and then the world service after the first bid. Each restart produced `recheck_required`. Verifying the previous journal left recording disabled until the operator rechecked it and the decision took effect. Withdrawal completed with the original order and one lot still reserved. There were zero recorded fills and the confirmed net remained `null`.

We saved 14 observations for a single receipt. Each reader processed the current format, the previous format and a previous reply omitting the campaign summary at each step. All refused a recorded fill count of one at every step and a confirmed net of zero after withdrawal. Each reader made 60 lookups including the call to establish the handle. Of 59 outcomes, 44 preserved valid replies and 15 refused contradictions. A final read after the error preserved the last state. Each read-only replay sent 3,375B and received 923,768B in HTTP bodies.

## Validation cost and transfer sizes

For each of `draft`, `pending`, `settled` and `zero` in the [comparison data](https://github.com/hyophyop/qmtl/tree/next/verification/m46-recording-summary), we reversed the starting order across two rounds in each of two independent builds. We read existing runs through the synchronous APIs on macOS arm64 (Darwin 25.5.0), Python 3.11.18 and Rust release builds. A local HTTP server returned identical responses. The functional tests on installed packages also cover async clients.

- For each case, after 12 warmup pairs per round, we alternated 2,048 pairs of Python checks, 384 Python round trips and 768 Rust round trips. Validation covers the receipt, progress and summary of a decoded response. A round trip includes serialization, local HTTP, decoding and validation. The samples include timing and log writes with flushing. They exclude connection setup, ledger generation and venue traffic. Other workloads on the Mac were uncontrolled.
- Each read had the same HTTP body sizes before and after. Requests were 56B. Responses were 12,960B, 15,793B, 15,618B and 14,500B in the order above. Headers are excluded. The replay of 196 lookups plus the initial health check sent 10,991B and received 2,616,951B. The separate installation project received 2,610,012B.
- Each table shows the range of relative changes across 16 comparisons, the largest observation and total time. A positive sign means more time. The raw data include p95, maximum and system load for each round.

**Before adding the checks and with the selected implementation**

| Measured path | p50 change | p99 change | Largest observed maximum before → after (ms) | Total before → after (ms) |
| --- | ---: | ---: | ---: | ---: |
| Python response checks | +11.01% to +15.54% | +2.78% to +40.50% | 4.003 → 4.244 | 1633.36 → 1847.83 |
| Python round trip | +0.07% to +2.93% | −46.69% to +8.49% | 11.177 → 14.417 | 5031.78 → 5137.48 |
| Rust round trip | −0.14% to +1.38% | −1.27% to +237.29% | 33.930 → 19.228 | 8489.24 → 8495.58 |

**First implementation with equivalent checks and after simplification**

| Measured path | p50 change | p99 change | Largest observed maximum before → after (ms) | Total before → after (ms) |
| --- | ---: | ---: | ---: | ---: |
| Python response checks | −6.20% to −4.73% | −18.85% to +3.03% | 3.744 → 4.028 | 1940.17 → 1837.18 |
| Python round trip | −1.39% to +1.99% | −9.48% to +205.41% | 14.340 → 15.455 | 5149.80 → 5148.15 |
| Rust round trip | −0.81% to +0.87% | −12.42% to +16.75% | 17.173 → 23.218 | 8600.37 → 8663.58 |

One journal pass checks requests and notices, identifying fills within each order. Python also skips repeated comparisons of identical JSON values. All 16,330 Python campaign boundary outcomes and 16,748 [first attempt and interval outcomes](summary_observations.md) agreed before and after simplification. Against the first implementation with equivalent checks, median Python validation time fell by 4.73–6.20% in all 16 comparisons. Skipping repeated comparisons of identical values alone lowered it by 4.4–5.4%. Relative to the version predating these checks, total validation time rose by 13.1% and total round-trip time by 2.1% for Python and 0.1% for Rust.

In one round for `zero`, Rust round-trip p99 rose from 1.162ms before the checks to 3.921ms. Python round-trip p99 rose from 1.121ms before simplification to 3.424ms. The [extended measurements](https://github.com/hyophyop/qmtl/blob/next/scripts/recheck_recording_summary.sh) reused the same responses and binaries after the installation checks ended. They alternated the starting order across all four cases with 2,048 round-trip pairs and 4,096 Python validation pairs per round. In those comparisons the two orders for `zero` gave p99 times in milliseconds of 0.794 → 0.775, 0.849 → 0.827 for Rust and 1.029 → 1.063, 0.949 → 0.891 for Python. We kept the original outliers. These results do not establish a live deadline guarantee.

## Reproduce

Use the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and full Git history. The [script](https://github.com/hyophyop/qmtl/blob/next/scripts/reproduce_recording_summary.sh) extracts the code into a temporary directory, captures paper responses from the previous version once and reads the same data in three versions of the Python and Rust SDKs. A fourth Python revision isolates one optimization. The first and last output lines identify the result directory. Keep `paper.json` local because it contains project identifiers.

```sh
log=$(mktemp)
bash scripts/reproduce_recording_summary.sh >"$log" &&
  bash scripts/recheck_recording_summary.sh "$(tail -1 "$log")"
tail -1 "$log"
uv run --locked python -m pytest -q tests/test_recording_summary_contract.py tests/scripts/test_recording_summary_evidence.py
bash scripts/check_install.sh
```

`previous` predates the checks, `initial` checks the journal in two passes and `checked` is the selected implementation. `simplify` directly compares `initial` and `checked`. `scalar` isolates the Python change to skip repeated comparisons after the single-pass change. `forward` and `reverse` alternate the starting reader. The `rebuild/` directory holds the timings from a separate build. The `extended/` directory contains the larger samples. We kept one copy of identical decision results from the two runs. Compare the four installed `recording_summary` lines with `installed.jsonl` and the four `recording_restarts` lines with `restarts.jsonl`.
