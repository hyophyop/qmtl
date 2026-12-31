# Evidence for research and recording runs

See the [design audit](design_audit.md) and [milestone results](design_results.md) for changes and regression tests in M47–M56. The earlier measurements below apply only to the builds and loads tested.

[Roadmap M7](../roadmap.md#m7) verified **two DAGs in Python and Rust, training at frozen observation times, and B1 approval, recording, withdrawal and reconciliation**. Local projects and external services used the same declarations. External orders numbered zero. These results grant no live approval, deadline guarantee or recovery guarantee for physical host loss.

- Start with the [first mean](../getting_started.md), then [training and grading](forecast.md), then [strategy and world reconciliation](campaign.md). The exercises have separate inputs and grants. B1 does not use the first mean as a trading signal.
- The [retained evidence](https://github.com/hyophyop/qmtl/tree/next/verification/m7-product) includes the measured sources and report digests in `index.json`, installation and handover results in `observed.json` and the installation stages and run history in `raw.json.gz`. Use the [progress log](progress.md) for current issue and PR status.

## Verify retained results

Prepare the [verification tools](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and run from the repository root. These commands recompute the retained M7 results, including from an archive without Git history. They require no new SDK installation, market download or executor startup.

```sh
(
  set -eu
  export UV_PYTHON=3.11 PYTHONPATH="$PWD/python"
  uv run --locked python -m scripts.verify_product --summary
  uv run --locked python -m scripts.latency_report verification/m7-product/load/first
  uv run --locked python -m scripts.action_report verification/m7-product/load/actions.json.gz
  uv run --locked python -m scripts.action_report verification/m7-product/load/paired.json.gz
  uv run --locked python -m scripts.budget_trial verification/m7-product/load/capacity
)
```

References such as `pairs[].startup` name a field under each SDK and mode in `observed.json`. For example, `pairs["qmtl-rs/distributed"]["startup"]` shows startup failures for Rust with external services. In `raw.json.gz` the `matrix` array holds the original observations. Look for the entry with `stage` equal to `matrix` and the same `sdk` and `mode`.

The verifier serializes paths and SHA-256 digests as sorted JSON and checks its digest against `f28bf0c73c4e…`. It can detect a change to the manifest itself without Git history. It rejects duplicate fields and changes of value type in `index.json`. The live eligibility flag `false` and the external order count `0` are distinct.

A [change to both required and observed quantities](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8100679252) passed the earlier file check. The verifier now reads all 61 [fixed M5 histories](https://github.com/hyophyop/qmtl/tree/next/verification/m5-latency) to compare relative arrival times, consumers, commands, refusals and final state. It checks M7 event ordering and reconstructs command and timing bytes to compare lengths and digests. The full observation log was checked at capture time. Its digest is retained.

The measured revision was [2a6bd65b](https://github.com/hyophyop/qmtl/commit/2a6bd65b). The host ran macOS 26.5.2 arm64 on a 10-core Apple M1 Max with GHC 9.14.1, Cabal 3.18.2.0, Python 3.11.18, Rust 1.100.1, JDK 25.0.2 and QuestDB 9.4.3. See `version` in `observed.json` for the full digests of runtime `ed6d4d4191df`, kernel `6ae4b90f5cbe`, host wheel `c0563c2dbe09` and crate `4bb24869c8d0`. Digests establish which installation produced a result. Rebuilding can change the bytes.

### Compare M7 sources

The following check passed on a clean checkout of the [M7 merge](https://github.com/hyophyop/qmtl/commit/fc497900a21e7e6b2b736f8ee44f324ef6ab45ac). If covered files have changed on a later revision, it fails with `Inputs differ from M7` and the affected paths. Run the [full suite](progress.md) for the current build even if the retained results still verify.

```sh
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.verify_product --compare-source --summary
```

Source comparison requires a QMTL Git worktree. An archive inside a different repository cannot use the enclosing repository's ignore rules. For an archive, run the retained evidence checks above.

`--compare-source` checks 259 files in this checkout, including product sources, measurement tools, the market reader and its independent aggregate, input contracts and both installation guides. It reports deletions, edits and new files Git does not ignore in the covered paths. The index excludes the later verifier `scripts/verify_product.py` itself and changes to commentary elsewhere.

## Comparison with earlier stages

Read the [D1–D5 decisions](../design/README.md) alongside the [implementation map](../architecture/implementation_traceability.md). Earlier measurements apply to their original environments.

| Stage | Comparison on this installation | How to check failures |
| --- | --- | --- |
| [M1](../roadmap.md#m1) | Per configuration, 25 D3 cases including closed bars, four for D4 and six for D5 | `operator_checks` in `raw.json.gz` and the [independent expectations](https://github.com/hyophyop/qmtl/blob/next/scripts/policy_cases.py). Check [refinement proofs](assurance.md) separately from the build. |
| [M2](../roadmap.md#m2) | Identical submissions, conflicting requests, forbidden promotion, missing capabilities and connection failures | `external_errors` shows seven failures per SDK and zero local owners started as a fallback |
| [M3](../roadmap.md#m3) | Pinned subscription across two submissions, storage delay and acknowledgement recovery | `recovery` covers four configurations and two dedicated stores. First result and reopen times below are separate measurements. |
| [M4](../roadmap.md#m4) | Ownership transfer, external service lifetime and upgrades | `guest.json`, `upgrade/` and [boundary cases #2139](https://github.com/hyophyop/qmtl/issues/2139). Reopen after an interrupted copy or a cancelled session. |
| [M5](../roadmap.md#m5) | A, B, B1, M and a registered operation. Evaluation, direct execution, worker execution, resume and withdrawal of one B1 definition. | Compare definitions, state and records using `strategy` and `typed_paper`. Compute times under load and account journal times were measured separately. |
| [M6](../roadmap.md#m6) | Approval, activation, stop, late fills, attribution and exclusion replay | `campaign/raw.json.gz` contains normal and incident trials and reasons for holds in all four configurations. `flow` covers the transfer of one project. |

The [six earlier counterexamples](https://github.com/hyophyop/qmtl/commit/d27a7b58) and [source recovery #2140](https://github.com/hyophyop/qmtl/issues/2140) have separate tests. The producer checks frozen input and computation order. Each consumer checks its own application history and actual delivery. An unseen stale sequence cannot update observations. Simultaneous expiry triggers one withdrawal for a pending order. The service owner handles shutdown and copying. The account ledger retains uncertainty about recorded dispatch.

## First use of each SDK

The installation guide requires a POSIX shell, compilers and dependencies, a Java executable and the pinned QuestDB module. Specify a fresh project directory for local use. The external mode needs a private operator profile and a trusted certificate. Connection failure never starts a local service. We compared the shell examples in both translations and ran the shared `demo`, `lookup`, `resume` and `trace` commands plus synchronous and asynchronous examples for both SDKs.

Times below are **cumulative seconds** from the start of environment creation, one observation per language. Offline installation used a prebuilt host wheel and crate with cached dependencies. Rust includes the shared runtime installation and a debug compilation. Diagnosis ends on reading `admit` and `forbidden` for denied promotion from `research`.

| SDK | Installed | First mean | Denial diagnosed |
| --- | ---: | ---: | ---: |
| Python | 0.255 | 3.592 | 3.593 |
| Rust | 13.158 | 17.271 | 17.272 |

The next table is a separate observation per configuration in ms. Startup ends at the readiness response. Time to first mean starts with another `ready` call in a ready session and includes both submissions and the first read of the two-tick mean at sequence 3. Reopen includes checking the original run and trace. Acknowledgement recovery starts with a manager crash at 13 applied and zero acknowledged and ends at 20 acknowledged. The boundary is the last historical sequence during continuous input.

| SDK | Mode | Startup | First mean | Reopen | Ack recovery | Boundary |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Python | `pseudo-distributed` | 3,616.30 | 79.64 | 2,696.84 | 361.69 | 4 |
| Python | `distributed` | 2,660.41 | 94.92 | 2,671.85 | 336.02 | 5 |
| Rust | `pseudo-distributed` | 3,100.09 | 72.07 | 2,505.23 | 340.59 | 5 |
| Rust | `distributed` | 2,821.92 | 83.44 | 2,491.81 | 360.17 | 5 |

All four configurations applied 12 and 13 once each across history 1–13 and subscription 12–20 in the [independent sample](../contracts/first_run.md). There were 20 spreads, 18 means, zero losses and zero duplicate effects. A storage gap at 12, a subscription gap at 14 and conflicting content at 13 prevented normal completion. Lost replies and restarts left one run and one subscription. The guided run had peaks of 14 and 14 waiting for application and acknowledgement respectively. These upper bounds count arrivals first for tied timestamps. The first exercise has no specified deadline.

We also followed the [installation guide](../getting_started.md) from a fresh source checkout. The kernel, wheel and runtime build matched all three identifiers above. Both languages gave a three-tick mean at sequence 14 and retained their original receipts across resume. They returned identical training, forecast and grading traces on one project. In the [recording exercise](campaign.md), activating B after the fill for A preserved separate orders and attribution. A [regression test](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_campaign.py) compares the account before B joins and after B stops. Tables above exclude timings from this installation.

For the [recovery exercise](forecast.md) we stopped the owners of a disposable project and removed only the Gateway confirmation for training. Grading lookup returned `recovery_required` with the original receipt and no result or reference. We resumed training in Python, traced the forecast in Rust and resumed grading in Python. All three references matched the originals.

We also tried [external access](../getting_started.md) on this extra installation. Rust looked up the Python `demo` and the client-only Python wheel traced it. After all 20 events were applied and acknowledged, we stopped the operator, restarted it and resumed the original run in Rust. Both uses of `Ctrl+C` removed the private profile created by this operator.

### When startup fails

The store took over 45 seconds to become ready in [the initial failure](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095529817) for [#2145](https://github.com/hyophyop/qmtl/issues/2145). Separately, the [installation test read a journal before readiness](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8095872694). It now checks `ready` first. The [startup contract](../architecture/architecture.md) and [boundary cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/startup.json) distinguish a busy address, failure to spawn, child exit, incomplete replies and late responses. In a [JVM settings comparison under load](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095807576), both variants timed out twice in eight attempts. We retained the default settings and deadlines.

The [additional JDK 26.0.1 trial](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8100219717) timed `demo` on fresh projects from launch to exit. Startup, submission and shutdown together took 7.423 and 3.585 seconds in Python and 3.948 in Rust. One-minute load averages were 10.21, 9.57 and 9.61 respectively. An initial check failed because it read `applied` as a count. Checking the sequence list and acknowledgement separately confirmed all 20 events in each of the three replies, including the first.

In `pairs[].startup` we forced only the storage child to exit early in all four installed combinations. Each local SDK and the external operator for each distributed case reported `questdb / startup_exited`. Both fresh and existing projects kept their previous receipt counts. After reopening the same paths we verified first acceptance for new projects and the same runs and traces for existing ones. See [recovery steps](services.md). Local supervision was tested on POSIX. Startup under heavy load and Windows local launch are outside the assurance here.

## Reopen the same revision

[Training and grading](../contracts/forecast.md) produced nine labels from ten quotes. The last application was at 575ms, model completion at 600ms, decision at 610ms, target at 650ms and label availability at 655ms. At a one-tick spread the rise rate was 2/3. A holding of 3 and target of 8 implied intent for 5 and a proposal for 3 after deducting 2 outstanding. Squared error was 1/9. The revised edition produced 1/3 and 4/9. This example establishes neither actual orders nor predictive performance.

The [first counterexample](https://github.com/hyophyop/qmtl/issues/2140#issuecomment-8092328707) allowed another request ID to change the revision after the check for quote 2 disappeared. In each installed configuration we removed a check, changed it or removed a result. Each fault held four requests covering identical, corrected, extended and mixed conflicting input. No new source row or order appeared. An unaffected subset remained readable. Restoring the evidence exposed the original value on the original run and yielded `source_conflict` for the attempted correction. Loss of both the original and its checks requires a separate backup.

In the [disjoint window counterexample #2141](https://github.com/hyophyop/qmtl/issues/2141#issuecomment-8092870807), another request committed sequence 11 at 650ms and blocked a valid decision at 600ms. For each configuration, `pairs[].source_windows` compares three valid submission orders and six clock conflicts across both boundaries after a restart. A separate refusal at 650ms left the same revision able to produce the score of 2/3 and squared error of 1/9 with the 600ms input. The [service tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_forecast.py) cover restoring evidence at a boundary and isolating a revision with conflicting clocks from an earlier installation.

## Transfer one project

We backed up a local Python project, moved it and fenced the retired path. Rust reconnected to the external service using TLS and retrieved the same data run and 20 effects. After recording O8, separate interruptions of the DAG manager and world service blocked new records until revalidation and fresh operator confirmation. The two interruptions took 0.480s and 0.464s respectively through recheck and resume. Backup, transfer, certificate setup and verification in Rust took 3.599s. The original approval cannot resume activity under transferred custody.

| State of one run | Recorded | Fills | Reserved | Cash | Holding | Fees | Marked value |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| O8 recorded and then stopped | 1 | 0 | 1 | 100,000 | 1 | 0 | 100,400 |
| After late F8 | 1 | 1 | 0 | 99,590 | 2 | 10 | 100,390 |

Amounts are in USD cents. Stopping preserved the reservation. Separately, the [two-strategy world](campaign.md) had one normal and one incident trial per configuration. Applying Q60 in B 51ms after receipt changed decision 22 to the expiry of Q59. Stopping B before its first record reduced both records and fills from two to one. The difference between the normal marked value of 100,780 and incident value of 100,790 came from 10 cents of fees. It cannot be attributed to latency alone.

After correcting balance differences in a synthetic external statement, the unassigned U0 reservation of one still prevented new reservations. A separate fixed-price exclusion replay gave B an attribution of 720 cents and marginal values of 720 with idle cash and −280 with reallocation. These estimates are separate from realized results in the recording world.

## Interruption and migration bounds

Prepare a recoverable backup following the [service guide](services.md). The table covers one migration to journal version 7 from each M4–M6 merge and the schema 5 and 6 previews (V5 and V6). Restart followed an interruption after upgrading only the world and event journals. Old writers and mixed builds were refused. Original receipts and 20 events, applications and acknowledgements matched. The producer generation advanced from 1 to 3.

| Starting point | Prior journal | Seconds to interruption | Seconds to reopen and trace |
| --- | ---: | ---: | ---: |
| M4 [31d0532a](https://github.com/hyophyop/qmtl/commit/31d0532a3ed8647a9562b51bcfce3cab38d46f32) | 2 | 2.732 | 2.878 |
| M5 [276cfb1a](https://github.com/hyophyop/qmtl/commit/276cfb1a03346feee1f628afe948bfa2067c6011) | 3 | 2.176 | 2.377 |
| M6 [b69f8f60](https://github.com/hyophyop/qmtl/commit/b69f8f60875bac2e01b169100a133881ac3c5920) | 4 | 2.194 | 2.388 |
| V5 [b2cfeedc](https://github.com/hyophyop/qmtl/commit/b2cfeedcb7efde355c6133b972e3efcc0f0e5c96) | 5 | 2.163 | 2.463 |
| V6 [31697ff2](https://github.com/hyophyop/qmtl/commit/31697ff2b5304291f29f6c0d9687ea1fdc7da334) | 6 | 2.176 | 2.505 |

Each source retained the observer's revoked revision 2 on retry and returned revision 3 after regrant. The service rejected each earlier runtime identity. In the separate [kernel replacement control](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8096513182), the kernels from V5 and V6 were byte-identical to the current one and started under the same service code. Distinct kernels were rejected. Inspect `mixed_build`, `kernel_replacement` and `permission` separately in each file under `upgrade/`.

Existing M5, M6, V5 and V6 recordings retained a reservation of one and blocked new commands on build mismatch. M6, V5 and V6 also preserved account stops, late fills and U0 after statement correction. V5 and V6 retained the three study receipts and references across fitting, forecasting and grading, a score of 2/3, an error of 1/9 and zero study orders. These trials do not establish migration from every prior version or support downgrades.

TLS reconnection from a Linux 7.0.14 aarch64 guest on Docker Desktop took 235.92ms in Python and 206.28ms in Rust. Five external services and the forecast results survived. In a separate sender trial we preserved an independent journal while destroying the sender and temporary storage. It took 0.440 seconds from the start of dispatch until the replacement confirmed the digest. The previous epoch was rejected. Recovery required reconciliation with ten reserved, zero available and zero resends. The control without independent evidence required `recovery_required`. Both kernels ran on one physical machine.

## Support by load

**Both plans requiring 5ms processing or host recovery were held in normal and incident tests across all four configurations.** On the same B1 graph and account, `limit` returned `unmatched_scope`. The `host` plan also returned `unverified_host`. The separate load trials below cannot grant authority to a running project.

### Kernel and queue

We compared [predeclared criteria](replay.md) and [M5 inputs, commands and decisions](latency.md). Measurements used `-O1`, `+RTS -T -N2` and the same host’s monotonic clock, including instrumentation and logging. This was a shared machine. One, five and fifteen minute host load averages at the start of forward, reverse and operation trials were 7.9 / 9.0 / 9.7 · 9.2 / 8.0 / 8.6 · 11.5 / 11.8 / 10.7 respectively. `direct` uses the predefined graph. `python` and `rust` use declarations read from the respective SDK during preparation. All three process events in the same Haskell kernel. These observations cannot rank languages or placements.

Across 61 runs in the [load archive](https://github.com/hyophyop/qmtl/tree/next/verification/m7-product/load), 37,434 inputs and 4,637 expected command records matched. Totals include repeated replays of the same history. Receipt, handoff and completion counts and order matched, with no first divergence, missing command or duplicate command. We assess consumers separately. B1 allowed 5ms each for queue wait and a single action, 8ms for a replacement and zero misses. Burst recovery was due within one second after regular arrivals resumed. Unassessed runs include ingress alone, B on market files and the registered operation.

| Group | Runs | Inputs | Commands | Internal pass / fail / unassessed | Wait misses | Peak waiting | Recovered / tested |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `first` | 36 | 27,743 | 4,570 | 14 / 17 / 5 | 2,504 | 473 | 6 / 6 |
| `reverse` | 17 | 8,083 | 59 | 10 / 6 / 1 | 67 | 1 | — |
| `operation` | 8 | 1,608 | 8 | 2 / 2 / 4 | 1 | 2 | — |

The next table shows selected forward paths. Timing starts at scheduled expiry for timers and receipt for other actions. It ends at decision or the final required byte. Drain runs from the last receipt to final completion. Sends show misses / required. Normal traffic has 200 inputs at 50ms intervals. In `stress-commands`, 1,500 of 2,000 inputs spaced 1ms apart require actions.

| Path | Actions | p99 ms | Misses | Sends | Wait misses | Peak waiting | Drain ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `normal-direct` | 200 | 1.271 | 1 | 0 / 1 | 1 | 1 | 0.408 |
| `normal-python` | 200 | 1.353 | 0 | 0 / 1 | 0 | 1 | 0.721 |
| `normal-rust` | 200 | 1.016 | 0 | 0 / 1 | 0 | 1 | 0.144 |
| `stress-queue-150000` | 140 | 155.817 | 83 | 1 / 1 | 82 | 82 | 0.150 |
| `stress-ring-150000` | 140 | 156.177 | 82 | 1 / 1 | 81 | 82 | 0.188 |
| `stress-commands` | 1,500 | 1.217 | 0 | 0 / 1,500 | 0 | 12 | 0.033 |
| `market-peak.book_ticker.0` | 11,197 | 20.566 | 2,250 | 0 / 0 | 2,246 | 473 | 0.208 |

- With 80 simultaneous inputs, 60 subsequent inputs and a 150ms consumer pause, queue and ring recovery took 105.135ms and 105.849ms respectively. Recovery preserves earlier misses in the count.
- We replayed [four ten-second captures](https://github.com/hyophyop/qmtl/blob/next/verification/m7-market.json) separately with 11,197, 354, 308 and 261 rows. Inventory was at its limit with no commands. The largest file had p99.9 of 24.295ms. The comparison gives no live deadline. We omit p99.9 below 10,000 samples.
- Each dual-consumer placement covered 1,200 inputs in 60 seconds. Of 72 simulated forward and reverse selections, 60 retained the layout, 0 proposed a switch and 12 held. Savings after extra setup and search costs were positive in 0 cases during later windows. We kept the deployed placement.

Following a [missing comparison](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8098904727), we verified every combination of three history lengths, two evaluation lengths, three spike counts and two estimators once in each order. In `index.json` under `evidence.placements`, `late` counts selected layouts with any deadline miss by A, B or their queue during the later windows with both consumers present. Each combination counts once. Holds are outside the denominator. These policies share inputs, so the counts cannot estimate independent failure rates.

[Setting search time to −1ns](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8100515826) previously produced a reported saving even when the layout stayed the same. The verifier now recomputes the difference between the same windows of the two layouts, then deducts extra setup for a switch and the cost of search. Search time must be a nonnegative integer. A held choice cannot claim later costs or queue misses.

| Run | Keep | Proposed switch | Hold | Later misses / evaluated | Positive net savings |
| --- | ---: | ---: | ---: | ---: | ---: |
| `first` | 24 | 0 | 12 | 0 / 24 | 0 |
| `reverse` | 36 | 0 | 0 | 0 / 36 | 0 |

### Where market inputs first exceeded 5ms

We counted every quote that took more than 5ms from receipt to each stage in the four captures. `dequeue` marks removal from the queue, `reading` the start of the worker read, `decision` the decision without an order and `end` completion through logging. **The columns are cumulative and overlap.**

| Forward path | Quotes | Dequeue | Read start | Decode complete | Decision | Log complete |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `market-peak.book_ticker.0` | 11,197 | 2,246 | 2,247 | 2,250 | 2,250 | 2,262 |
| `market-peak.book_ticker.1` | 354 | 0 | 0 | 0 | 0 | 0 |
| `market-peak.quotes.0` | 308 | 0 | 0 | 0 | 0 | 0 |
| `market-peak.quotes.1` | 261 | 0 | 0 | 0 | 0 | 0 |

In the largest capture, 2,246 of 2,250 late decisions were already late at dequeue. Another 12 inputs met the decision deadline but took more than 5ms through logging. We compared the first such late completion and the next input in `samples` of `load/first/market-peak.book_ticker.0.json.gz`. Indices start at zero. Times are cumulative milliseconds from receipt of each input.

| Input index | Dequeue | Read start | Decode complete | Decision | Log complete |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 249 | 4.978 | 4.979 | 4.991 | 4.993 | 5.020 |
| 250 | 5.039 | 5.041 | 5.053 | 5.056 | 5.076 |

The timestamps locate the delays. They do not quantify how much one input's logging added to the next wait.

### First late input

`reverse` reverses the order of test paths. Input order stays the same in each run. The table shows the first action to exceed 5ms under normal B1 load and the total misses in its run. Input indices start at zero. Read, decision and completion are cumulative milliseconds since receipt of that input. `O8` completes with the last required byte of a new command. `none` ends at the decision because no command is required. Inspect `samples` in `load/{group}/normal-{path}.json.gz`.

| Group and path | Misses / total | First index | Command | Read | Decision | Completion |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| `first/normal-direct` | 1 / 200 | 30 | `none` | 5.767 | 5.920 | 5.920 |
| `first/normal-python` | 0 / 200 | — | — | — | — | — |
| `first/normal-rust` | 0 / 200 | — | — | — | — | — |
| `reverse/normal-direct` | 25 / 200 | 5 | `none` | 1.359 | 7.316 | 7.316 |
| `reverse/normal-python` | 9 / 200 | 25 | `none` | 4.928 | 5.012 | 5.012 |
| `reverse/normal-rust` | 0 / 200 | — | — | — | — | — |

Forward `direct` input 30 had already taken 5.735ms at dequeue. The worker read it at 5.767ms, finished decoding at 5.878ms, decided at 5.920ms and completed logging at 6.094ms. In reverse order the same input reached dequeue at 0.626ms, decision at 0.700ms and completion at 0.779ms. Neither run required a command for this input. The test does not isolate host contention or scheduling. A dash marks a run with no misses.

### Time through observation logging

Inputs without a command still incur measurement and logging costs. Of the same 1,200 inputs, **38** exceeded 5ms from receipt to consumer `end` after logging and any required dispatch. The worker emits its statistics afterwards. The count includes 35 late actions, so the last two columns overlap. Synchronization and crash recovery for the account store are measured separately below.

| Run and path | Consumer end p99 ms | Max ms | End over 5ms | Action misses |
| --- | ---: | ---: | ---: | ---: |
| `first/normal-direct` | 1.579 | 6.094 | 1 / 200 | 1 / 200 |
| `first/normal-python` | 2.228 | 3.671 | 0 / 200 | 0 / 200 |
| `first/normal-rust` | 2.188 | 3.243 | 0 / 200 | 0 / 200 |
| `reverse/normal-direct` | 10.892 | 19.003 | 27 / 200 | 25 / 200 |
| `reverse/normal-python` | 11.820 | 20.110 | 10 / 200 | 9 / 200 |
| `reverse/normal-rust` | 1.940 | 4.018 | 0 / 200 | 0 / 200 |

### Account records and dispatch interruption

Four synthetic paths ran 128 times each per sink. This separate serial measurement includes spending authority, ledger changes and record synchronization. Under the default setting, each file and local socket trial covered 1,408 required dispatch decisions and 1,664 commands with zero missing, incomplete or extra transmissions. Times are in ms. Two replacement subtypes and reservation conflicts among rejections overlap their parent counts. Withdrawal requires blocking dispatch.

The deadline is 8ms for replacements and 5ms for other required dispatch decisions. Across both sinks, 2,708 of 2,816 missed their deadlines in the default installation test. The eight paired comparisons against the earlier build below recorded 2,758 misses in a separate sample.

| Action | Per sink | File p50 / p99 | Misses | Socket p50 / p99 | Misses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Required dispatch | 1,408 | 14.978 / 49.285 | 1,357 | 14.908 / 49.183 | 1,351 |
| New | 512 | 15.676 / 22.128 | 512 | 15.720 / 25.197 | 512 |
| Amend | 256 | 10.374 / 19.322 | 256 | 10.379 / 17.378 | 256 |
| Cancel | 256 | 5.238 / 8.925 | 205 | 5.166 / 10.336 | 199 |
| Replace | 256 | 32.052 / 64.688 | 256 | 35.069 / 57.256 | 256 |
| After finality | 128 | 42.155 / 65.240 | 128 | 43.037 / 64.141 | 128 |
| Overlapping obligations | 128 | 21.025 / 29.540 | 128 | 21.041 / 35.069 | 128 |
| Hedge | 128 | 15.624 / 21.805 | 128 | 15.723 / 23.416 | 128 |
| No order | 512 | 5.129 / 9.579 | 372 | 5.122 / 8.435 | 364 |
| Rejected | 640 | 10.779 / 24.681 | 640 | 10.598 / 25.984 | 640 |
| Reservation conflict | 512 | 5.148 / 10.158 | 381 | 5.162 / 7.815 | 383 |
| Withdrawal block | 128 | 21.024 / 30.035 | 128 | 21.107 / 37.931 | 128 |

A separate sample crossed default synchronization with a process-failure-only candidate for 32 cycles in predeclared order. The denominator counts every decision that must produce a dispatch.

| Sink | Policy | Misses / required | p50 ms | p99 ms |
| --- | --- | ---: | ---: | ---: |
| `record` | `full` | 691 / 704 | 15.935 | 61.022 |
| `record` | `process_wal` | 26 / 704 | 0.875 | 17.729 |
| `socket` | `full` | 687 / 704 | 15.873 | 53.972 |
| `socket` | `process_wal` | 21 / 704 | 0.879 | 8.683 |

We retained the default. Halting the sender before the first byte, after a partial write or after acceptance with a lost reply led to zero resends. Rechecking during preparation held eleven cases and let only the unchanged case proceed. Among 3,072 separate budget trials, delegated contention for the final capacity granted one request and rejected one in each of 256 trials. Unused delegated capacity unavailable to another consumer summed to 1,280 units. Simulated budget return times exclude actual venue effects and fills.

### When required dispatch decisions missed their deadlines

Each decision has one start. A replacement includes both the cancellation and the new command. For each [action interval](https://github.com/hyophyop/qmtl/blob/next/scripts/action_cases.py), we counted misses just before the final event’s `Journal.apply`, upon its return and immediately after writing the first and last bytes of the final command. The counts are cumulative. Time through return includes earlier events, computation, record checks and synchronization.

| Sample | Setting | Sink | Required | Before call | On return | First byte | Last byte |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `actions` | `full` | `record` | 1,408 | 1,083 | 1,347 | 1,354 | 1,357 |
| `actions` | `full` | `socket` | 1,408 | 1,068 | 1,348 | 1,351 | 1,351 |
| `paired` | `full` | `record` | 704 | 558 | 691 | 691 | 691 |
| `paired` | `full` | `socket` | 704 | 553 | 686 | 687 | 687 |
| `paired` | `process_wal` | `record` | 704 | 16 | 26 | 26 | 26 |
| `paired` | `process_wal` | `socket` | 704 | 9 | 21 | 21 | 21 |
| `dispatch` | A | `record` | 1,408 | 1,152 | 1,408 | 1,408 | 1,408 |
| `dispatch` | A | `socket` | 1,408 | 1,150 | 1,408 | 1,408 | 1,408 |
| `dispatch` | B | `record` | 1,408 | 1,113 | 1,371 | 1,378 | 1,378 |
| `dispatch` | B | `socket` | 1,408 | 1,107 | 1,377 | 1,379 | 1,380 |

In `load/actions.json.gz`, 2,695 of 2,708 misses were late on return. All 13 later misses were cancellations. In `load/paired.json.gz` the process-failure-only setting missed 47 deadlines, all by return. Over eight pairs in `cost/dispatch.json.gz`, baseline A and candidate B had 2,816 and 2,748 misses by return. The ten later misses on B were also cancellations. Shortening only the final write leaves the earlier misses in place.

## When a reply is interrupted

In each [SDK and deployment mode](services.md), the [complete JSON prefix](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/response_completion.json) arrived four bytes short of the announced size before the connection closed. See `responses` in each entry of `observed.json` under `pairs` for the [transport decisions](../architecture/architecture.md).

- The 12 `ready`, `lookup` and `trace` calls reported `transport / connection_failed`. The eight `submit` and `resume` calls reported `gateway / outcome_unknown`. The server handled each call once.
- In each project the original ID located the same receipt and run, matching applications 1–20 and results. There were zero automatic retries, additional receipts, applications or recording commands.
- In the other direction the [service test](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_services.py) cuts a publish request. It checks for zero receipts and runs before sending the entire request once and checking for a single acceptance. The [connection test](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_responses.py) checks that an incomplete permission change preserves the prior revision.

### When a kernel decision is interrupted

[One exchange inside the service](../architecture/architecture.md) also requires a complete response. In the [first counterexample](https://github.com/hyophyop/qmtl/issues/2148#issuecomment-8097642959) a later call received the previous decision after a read failure. [Boundary tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_kernel_exchange.py) check for zero new requests on the affected pipe after a stalled write, a split reply with a late newline, an interrupted read or cancellation. A complete domain refusal still permits the next request.

The [recording kernel test](https://github.com/hyophyop/qmtl/issues/2148#issuecomment-8097855429) interrupted the read just as the next decision became available. The journal retained its three events. Reopening the owner and resuming the original request added one event and one recording command. A repeat left four events and produced no further command. This test runs separately from the load measurements.

```sh
cabal build exe:qmtl-kernel
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -p no:cacheprovider -q -W error \
  tests/runtime/test_kernel_exchange.py tests/runtime/test_recording_continuation.py
```

## Reading the same request after revocation

In [the counterexample for #2146](https://github.com/hyophyop/qmtl/issues/2146#issuecomment-8096259577), losing the setting that recorded revocation could make an earlier approval effective again. All four installed combinations repeated the sequence in the [read access contract](../contracts/core_loop.md) and [independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/read_permission.json). Inspect `permissions` for each entry in `pairs` in `observed.json`.

| Intervention | Observed result |
| --- | --- |
| Repeat allow → revoke → repeat revoke → allow again → repeat allow | Revisions 1 → 2 → 2 → 3 → 3, including world service restarts. |
| Interrupt five kinds of write during a change | The initial setting survived. No change partially committed. |
| Damage six kinds of record after a change | Lookup, resume, trace, submit, recording resume and permission changes were withheld. Revocation survived repair. |
| Resume the same ID after regrant | The original analysis remained readable. B1 paused before the first command could not proceed on the older approval. Extra receipts, executions and commands all numbered zero. |

The [service unit tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_read_permission.py) fix revisions between processing steps to check changes before disclosure. The installed trials cover interruption and recovery of actual journals. Operators must use a separate backup and reconciliation for loss of both originals or rollback of the entire volume.

## Run the accepted plan

The [first counterexample](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8094881459) for [receipt evidence #2144](https://github.com/hyophyop/qmtl/issues/2144) let publication proceed without acceptance evidence. Reversing the stored bid and ask ports after submission yielded spreads of −1, −2 and −3 with a first mean of −2 ticks.

We checked `pairs[].receipts` against [independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/receipt_confirmation.json). In each pair, seven missing, altered or failed initial writes added zero receipts and zero runs. After commit we separately changed the executable definition, removed acceptance evidence and removed its verification record. Lookup, resumption and resubmission all stopped with `recovery_required` at `receipt`. Once restored, the same run returned the first three spreads of 1, 2 and 3 with a mean of 2 ticks. There were no additional runs or applications.

When only the commit observation was missing, `durable_ns` remained unmeasured. Reordering tags and restarting the Gateway retained the same run. A [separate test](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_paper.py) covers missing custody for recording. Losing the receipt and its verification record together or altering both the original and the digest is outside this trial.

## Resume an unconfirmed write

In the [first counterexample](https://github.com/hyophyop/qmtl/issues/2143#issuecomment-8094523044) for [partial records #2143](https://github.com/hyophyop/qmtl/issues/2143), a run appeared complete with zero of ten source rows recorded and no write error. We skipped or changed rows without reporting write errors in disposable projects. We compared `pairs[].confirmations` across all four installed combinations to the [independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/confirmation_failures.json).

| Altered record | Cases per combination | Initial runs / observations / confirmations | Resume, lookup and restart with the original receipt |
| --- | ---: | --- | --- |
| DAG result or observation | 4 | 0 / 0 / 0 | 1 / 10 / 1 |
| Gateway confirmation | 2 | 1 / 10 / 0 | 1 / 10 / 1 |

All initial replies reported `recovery_required`. Each run retained its result digest from the first successful write. For dispatch, `load/confirmed.json` checks the [execution contract](../architecture/execution.md) separately. Missing entries or positions, deletion of the last entry and a changed dispatch preserved ten reserved units and three earlier entries. The command counts at failure, retry after repair, repeat and repeat after restart were 0, 1, 0 and 0. We separately tested [exceptions and failed commits](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_recording_continuation.py). Simultaneous loss of every original and check after commit remains unverified.

[Saving a later result #2149](https://github.com/hyophyop/qmtl/issues/2149) started with [quote 6 disappearing while writing quote 11](https://github.com/hyophyop/qmtl/issues/2149#issuecomment-8098015232). During forecasting and grading we deleted or altered an earlier observation, parent result or Gateway confirmation. All 12 faults in each of four combinations withheld publication at `research_journal`. Compare [the expectations per owner](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/study_append.json) with `pairs[].lineage`.

- A failed DAG write left the previous 10 or 11 observations and parent results intact. When only Gateway confirmation failed, the new observation and DAG result also survived.
- The parent remained readable and another revision completed. After removing the fault, we resumed, repeated and looked up the same ID, then looked it up again after both services reopened. Receipts and result references matched, with zero orders.

[Ancestor evidence #2150](https://github.com/hyophyop/qmtl/issues/2150) covers fit to forecast, forecast to grade and fit to grade. It includes [two owners with individually valid but different results](https://github.com/hyophyop/qmtl/issues/2150#issuecomment-8099699170). We checked [three relationships and seven faults](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/study_lineage.json) in all four configurations, 84 cases in `pairs[].parents`.

- In each case lookup, trace, resume and resubmission of an existing run returned `research_journal / recovery_required`. Submitting, resuming and repeating a new request had the same outcome. Only the new receipt was added, with no new observations, results, confirmations or orders. A separate revision completed.
- After restoration, resuming the new ID added one result and one confirmation. Repetition and restarting both owners preserved the reference. Earlier runs retained their results. See the [contract](../contracts/forecast.md) and [service tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_forecast.py) for refusal of unknown references and requests by other subjects.

## Send less data for the same records

For [#2142](https://github.com/hyophyop/qmtl/issues/2142), A is [75c377d1](https://github.com/hyophyop/qmtl/commit/75c377d1) and B is [2a6bd65b](https://github.com/hyophyop/qmtl/commit/2a6bd65b). Each comparison repeated the [A B B A order](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_continuation.json) eight times. Dispatch used the same four paths for files and local sockets with default `FULL` synchronization. A local Python session completed training, forecasting and grading, then performed lookup, resume and trace on each run. Check timing, records and bytes in `cost/raw.json.gz` and `cost/observed.json`.

After an [interruption](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8099881343) we preserved three files from the first comparison and eight additional SDK pairs. We restored A’s kernel from its wheel and verified the original kernel and runtime digests on both sides. The incomplete dispatch series had no saved samples. We restarted all eight dispatch pairs.

- A replayed the dispatch journal twice per event. B advances by one event when the position and every entry match the previous commit. A change, restart or failure requires replay. Both builds check authorization and reservations.
- For studies, B checks acceptance and result digests across both owners. The Gateway rebuilds the reference and trace from the returned result and original submission. Each call checks the subject, current permission, sources and parent runs.

We measured internal transfers separately from timing. The kernel pipe covers 79 events once in both directions including line breaks, excluding setup and verification. For nine calls, study HTTP includes the Gateway–DAG JSON bodies shown separately. Do not add those rows. HTTP counts include request and status lines, headers and bodies. They exclude TCP and TLS costs.

| Boundary | Build | Round trips | Request B | Response B | Total B |
| --- | --- | ---: | ---: | ---: | ---: |
| Kernel pipe | A | 158 | 245,693 | 352,334 | 598,027 |
| Kernel pipe | B | 79 | 14,165 | 23,162 | 37,327 |
| Study bodies | A | 9 | 7,569 | 6,913 | 14,482 |
| Study bodies | B | 9 | 2,235 | 2,541 | 4,776 |
| Study HTTP | A | 9 | 10,488 | 8,230 | 18,718 |
| Study HTTP | B | 9 | 5,151 | 3,522 | 8,673 |
| Permission HTTP | A | 36 | 14,290 | 9,610 | 23,900 |
| Permission HTTP | B | 36 | 14,290 | 8,278 | 22,568 |

With free slots A opened nine study HTTP connections and B opened one. The [permission checks](../architecture/architecture.md) matched subjects and actions for all 36 requests in the two readers’ order. A opened 36 connections and B opened two. When B’s slots were occupied all nine study requests and 36 checks used individual connections. Each request obtained a fresh decision and response.

After [two transfer experiments](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098437957), we left buffering unchanged and removed the server version header from JSON replies. Request logging, date, content type and length stayed in place. The difference in permission HTTP is 37 bytes per reply, or 1,332 bytes overall.

The table uses ms from `perf_counter_ns`. The final column counts cycles with a lower median in B. One-minute load averages at block start ranged from 11.31–15.55 for dispatch and 14.99–15.42 for studies. Alternating the order reduces order effects on a shared host. These measurements do not isolate individual changes.

| Interval | Samples per build | A p50 / p99 | B p50 / p99 | Lower median in B |
| --- | ---: | ---: | ---: | ---: |
| Journal event | 2,528 | 6.330 / 12.076 | 5.686 / 11.078 | 8 / 8 |
| Episode drain | 128 | 133.475 / 190.719 | 118.717 / 191.961 | 8 / 8 |
| Including setup and checks | 128 | 196.408 / 282.705 | 179.545 / 278.730 | 8 / 8 |
| SDK call | 144 | 3.793 / 6.044 | 2.826 / 4.467 | 8 / 8 |
| SDK burst of nine | 16 | 34.459 / 39.168 | 25.876 / 28.818 | 8 / 8 |

An event spans entry through commit or the last command byte. Episode drain spans readiness through the last event. Setup and checks also include journal creation, reading the sink, replay and duplicate keys. SDK timing covers each call to return and the first call to the ninth return. With 16 bursts p99 is the observed maximum.

Both builds agreed on inputs, decisions and 139,072 bytes across 416 commands at the sinks. Median event and episode times fell in B. Episode p99 rose from 190.719ms to 191.961ms. The maximum event rose from 38.045ms to 77.483ms and the maximum episode from 214.211ms to 308.350ms. A completed transfer may still miss its deadline.

| Build | Sink | Required | Unissued | Unfinished | Missed deadline |
| --- | --- | ---: | ---: | ---: | ---: |
| A | record | 176 | 0 | 0 | 176 |
| A | socket | 176 | 0 | 0 | 176 |
| B | record | 176 | 0 | 0 | 176 |
| B | socket | 176 | 0 | 0 | 174 |

### Separate SDK session comparison

SDK p99 rose in the [earlier candidate and follow-up plan](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8095299082). To check this finding we ran eight additional fresh projects per build, separate from the first comparison above. Each pair retained eight A·B·B·A cycles and the same operation order. The verifier checks project identities and measurement times for overlap in `cost/repeat.json.gz`. SDK calls had no specified deadline. Startup and preparation were outside these intervals.

One-minute load averages ranged from 14.51–16.95. `call_ns` covers all calls and `drain_ns` covers a burst of nine. All rows are in ms. The last column counts the session pairs out of eight in which B had a lower p50 and p99 respectively. Displayed quantiles pool the underlying observations across pairs.

| Interval | Samples per build | A p50 / p99 | B p50 / p99 | Pairs lower in B p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `call_ns` | 1,152 | 3.914 / 6.253 | 2.887 / 5.430 | 8 / 7 |
| `drain_ns` | 128 | 35.464 / 49.725 | 26.092 / 72.677 | 8 / 7 |
| `lookup` | 384 | 3.961 / 6.896 | 2.921 / 6.477 | 8 / 7 |
| `resume` | 384 | 3.884 / 7.033 | 2.806 / 5.560 | 8 / 7 |
| `trace` | 384 | 3.912 / 5.640 | 2.911 / 4.649 | 8 / 8 |

Median calls and bursts fell in all eight pairs and each p99 fell in seven pairs. Pooled burst p99 was higher in B. Two consecutive bursts in pair seven took 209.405ms and 72.677ms. The first three lookups in the longer burst took 79.074ms, 64.465ms and 41.834ms. These observations do not identify the cause of the delay.

### Long delays across 32 more SDK pairs

We followed the [additional measurement plan](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8099675371) on the same two builds. All 64 projects in `cost/tail.json.gz` are distinct from one another and the previous 18. We kept the order and checks for every pair. We rechecked all replies and timings for 4,608 calls and 512 bursts per build separately from the first two samples. One-minute load ranged over 6.52–9.13. All times are in ms.

| Interval | Samples per build | A p50 / p99 / max | B p50 / p99 / max | Pairs lower in B p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `call_ns` | 4,608 | 2.988 / 5.393 / 22.421 | 2.227 / 3.778 / 10.599 | 32 / 29 |
| `drain_ns` | 512 | 27.183 / 48.355 / 75.481 | 20.192 / 33.445 / 41.953 | 32 / 31 |
| `lookup` | 1,536 | 3.074 / 6.541 / 20.058 | 2.278 / 3.830 / 9.657 | 32 / 26 |
| `resume` | 1,536 | 2.942 / 5.464 / 22.421 | 2.181 / 3.651 / 10.599 | 32 / 29 |
| `trace` | 1,536 | 2.961 / 5.145 / 14.699 | 2.229 / 3.868 / 9.090 | 32 / 26 |

Median calls and bursts fell in all pairs. The p99 fell for calls in 29 pairs and bursts in 31. Host load was lower than during the eight-pair series. We started no additional builds or checks during this sample and did not control other users’ work. These observations cannot explain the earlier delays or predict gains elsewhere.

### Additional dispatch episodes

After [episode p99 rose in an earlier build](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098281292), we measured another eight pairs in the same order with the same synchronization. All episodes in `cost/dispatch.json.gz` began after the first comparison. Each pair had to match on inputs, decisions, bytes and synchronization before we pooled the original timings. One-minute load averages ranged over 5.18–12.27. The p50 and p99 values are in ms. The final column counts pairs where each quantile fell.

| Interval | Per build | A p50 / p99 | B p50 / p99 | Pairs lower in B p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `drain_ns` | 1,024 | 127.303 / 173.595 | 113.570 / 154.563 | 8 / 7 |
| `event_ns` | 20,224 | 6.128 / 11.063 | 5.422 / 10.145 | 8 / 8 |
| `verified_ns` | 1,024 | 187.151 / 238.360 | 171.614 / 218.597 | 8 / 7 |

| Build | Sink | Required | Unissued | Unfinished | Late |
| --- | --- | ---: | ---: | ---: | ---: |
| A | record | 1,408 | 0 | 0 | 1,408 |
| A | socket | 1,408 | 0 | 0 | 1,408 |
| B | record | 1,408 | 0 | 0 | 1,378 |
| B | socket | 1,408 | 0 | 0 | 1,380 |

Pooled p50 and p99 fell for all three intervals. The maximum event fell from 56.358ms to 22.716ms and the maximum episode from 241.128ms to 180.694ms. In one of eight pairs episode p99 rose. In B, 2,758 of 2,816 required decisions missed their deadlines. Plans requiring 5ms service remain on hold under these conditions.

In a [separate diagnostic](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098580216), database transaction exit took 80.76% of the candidate's total caller time in `Journal.apply`. Kernel calls took 14.70% and checking all persisted records took 1.33%. Transaction exit includes waiting. We kept synchronization and all record comparisons before authorizing a send. The 128 episodes with these additional probes are separate from the tables above.

### Total time in the measured intervals

Each row sums the time from readiness to the last dispatch event, or from the first SDK call to the ninth response. The totals exclude installation and gaps between intervals. The samples remain separate. The two initial samples come from `cost/raw.json.gz`. The other rows name files under `cost/` without the extension.

| Source | Intervals per build | A seconds | B seconds |
| --- | ---: | ---: | ---: |
| `raw/recording` | 128 | 17.101 | 15.589 |
| `dispatch` | 1,024 | 129.517 | 116.137 |
| `raw/study` | 16 | 0.559 | 0.417 |
| `repeat` | 128 | 4.617 | 3.619 |
| `tail` | 512 | 14.288 | 10.629 |

## Rerun on a new installation

Leave prior results intact. Full Git history, the [build tools](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md), Docker Desktop and network access for the market inputs are required. External service credentials and packages must remain private. The following commands measure in a fresh worktree and verify from the original checkout. The worktree and private packages remain under `$out`.

```sh
(
set -eu
umask 077
export UV_PYTHON=3.11
export QMTL_JAVA="${QMTL_JAVA:-$(command -v java)}"
"$QMTL_JAVA" -version
out=$(mktemp -d /tmp/qmtl-m7.XXXXXXXX)
git worktree add --detach "$out/source" 2a6bd65b98c34c6dfc2ad8209e11af9447f3781b
git worktree add --detach "$out/base" 75c377d17b898d6634ac5a919e39c936ee3d5701
(
  cd "$out/source"
  bash scripts/install_questdb.sh "$out/questdb"
  export QMTL_QUESTDB_JAR="$out/questdb/questdb.jar"
  cabal update
  cabal build exe:qmtl-kernel
  (cd "$out/base" && cabal build exe:qmtl-kernel)
  run="$out/product"
  PYTHONPATH="$PWD/python" uv run --locked python -m scripts.recording_cost "$out/cost" --base "$out/base"
  PYTHONPATH="$PWD/python" uv run --locked python -m scripts.repeat_cost "$out/cost" --base "$out/base"
  PYTHONPATH="$PWD/python" uv run --locked python - "$out/base" "$out/cost/tail.json.gz" <<'PY'
import gzip
import json
from pathlib import Path
import sys

from scripts.recording_cost import capture

base, archive = map(Path, sys.argv[1:])
if archive.exists():
    raise SystemExit("choose a new capture")
sessions = [capture(base, "study_probe.py") for _ in range(32)]
data = json.dumps(sessions, separators=(",", ":")).encode()
with archive.open("xb") as stream:
    stream.write(gzip.compress(data, mtime=0))
PY
  uv run --locked python -m scripts.product_trial capture "$run" --retain-packages "$out/packages"
  mv "$out/cost" "$run/cost"
  uv run --locked python -m scripts.check_guest --packages "$out/packages" --report "$run/guest.json"
  mkdir "$run/upgrade"
  for stage in M4 M5 M6 V5 V6
  do
    PYTHONPATH="$PWD/python" QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" \
      uv run --locked python -m scripts.upgrade_trial --from-stage "$stage" > "$run/upgrade/$stage.json"
  done
  uv run --locked python -m scripts.market_observations "$out/market" --fetch \
    --capture 12 1796119551752000 1796119561752000 peak
  uv run --locked python -m scripts.product_load "$run/load" --packages "$out/packages" --market "$out/market"
)
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.verify_product "$out/product" --seal --summary
printf '%s\n' "$out"
)
```

The affected paths must be measured again after changes to the build, SDK, data revision, clocks, load, deadlines, synchronization, placement or failure scope. Use `--seal` once per new archive from the specified source revision. For a changed product, version its evidence and verifier together. Historical results cannot authorize deadlines or permissions in a new environment.
