# Evidence for research and recording runs

[Roadmap M7](../roadmap.md#m7) verified **two DAGs in Python and Rust, training at frozen observation times, and B1 approval, recording, withdrawal and reconciliation**. Local projects and external services used the same declarations. External orders numbered zero. These results grant no live approval, deadline guarantee or recovery guarantee for physical host loss.

- Start with the [first mean](../getting_started.md), then [training and grading](forecast.md), then [strategy and world reconciliation](campaign.md). The exercises have separate inputs and grants. B1 does not use the first mean as a trading signal.
- The [retained evidence](https://github.com/hyophyop/qmtl/tree/next/verification/m7-product) includes the measured sources and report digests in `index.json`, installation and handover results in `observed.json` and the installation stages and run history in `raw.json.gz`. Use the [progress log](progress.md) for current issue and PR status.

## Verify retained results

Run in a checkout with the [verification tools](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md). The first command recomputes results from the retained observations and compares the current sources. Omit `--compare-source` to check the historical results alone in another revision. Verification needs no new SDK installation, market download or executor startup.

```sh
(
  export UV_PYTHON=3.11 PYTHONPATH="$PWD/python"
  uv run --locked python -m scripts.verify_product --compare-source --summary
  uv run --locked python -m scripts.latency_report verification/m7-product/load/first
  uv run --locked python -m scripts.action_report verification/m7-product/load/actions.json.gz
  uv run --locked python -m scripts.action_report verification/m7-product/load/paired.json.gz
  uv run --locked python -m scripts.budget_trial verification/m7-product/load/capacity
)
```

References such as `pairs[].startup` name a field under each SDK and mode in `observed.json`. For example, `pairs["qmtl-rs/distributed"]["startup"]` shows startup failures for Rust with external services. In `raw.json.gz` the `matrix` array holds the original observations. Look for the entry with `stage` equal to `matrix` and the same `sdk` and `mode`.

The verifier serializes paths and SHA-256 digests as sorted JSON and checks its digest against `6262a706ef0c…`. It can detect a change to the manifest itself without Git history.

`--compare-source` checks 256 files in this checkout, including product sources, measurement tools, the market reader and its independent aggregate, input contracts and both installation guides. It reports deletions, edits and new files Git does not ignore in the covered paths. The index excludes the later verifier `scripts/verify_product.py` itself and changes to commentary elsewhere.

The measured revision was [c4da3415](https://github.com/hyophyop/qmtl/commit/c4da3415). The host ran macOS 26.5.2 arm64 on a 10-core Apple M1 Max with GHC 9.14.1, Cabal 3.18.2.0, Python 3.11.18, Rust 1.100.1, JDK 25.0.2 and QuestDB 9.4.3. See `version` in `observed.json` for the full digests of runtime `d48d4b47696f`, kernel `6ae4b90f5cbe`, host wheel `c31bd3d9b0b9` and crate `76ab6919318b`. Digests establish which installation produced a result. Rebuilding can change the bytes.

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
| Python | 0.725 | 5.861 | 5.864 |
| Rust | 20.314 | 27.713 | 27.716 |

The next table is a separate observation per configuration in ms. Startup ends at the readiness response. Time to first mean starts with another `ready` call in a ready session and includes both submissions and the first read of the two-tick mean at sequence 3. Reopen includes checking the original run and trace. Acknowledgement recovery starts with a manager crash at 13 applied and zero acknowledged and ends at 20 acknowledged. The boundary is the last historical sequence during continuous input.

| SDK | Mode | Startup | First mean | Reopen | Ack recovery | Boundary |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Python | `pseudo-distributed` | 4,906.84 | 343.64 | 3,512.40 | 467.10 | 4 |
| Python | `distributed` | 3,647.20 | 258.21 | 3,239.14 | 405.55 | 5 |
| Rust | `pseudo-distributed` | 4,864.97 | 119.48 | 2,995.90 | 345.69 | 5 |
| Rust | `distributed` | 3,139.40 | 139.45 | 4,696.55 | 299.99 | 7 |

All four configurations applied 12 and 13 once each across history 1–13 and subscription 12–20 in the [independent sample](../contracts/first_run.md). There were 20 spreads, 18 means, zero losses and zero duplicate effects. A storage gap at 12, a subscription gap at 14 and conflicting content at 13 prevented normal completion. Lost replies and restarts left one run and one subscription. The guided run had peaks of 14 and 14 waiting for application and acknowledgement respectively. These upper bounds count arrivals first for tied timestamps. The first exercise has no specified deadline.

We also followed the [installation guide](../getting_started.md) from a fresh source checkout. The kernel, wheel and runtime build matched all three identifiers above. Both languages gave a three-tick mean at sequence 14 and retained their original receipts across resume. They returned identical training, forecast and grading traces on one project. In the [recording exercise](campaign.md), activating B after the fill for A preserved separate orders and attribution. A [regression test](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_campaign.py) compares the account before B joins and after B stops. Tables above exclude timings from this installation.

We also tried [external access](../getting_started.md) on this extra installation. Rust looked up the Python `demo` and the client-only Python wheel traced it. After all 20 events were applied and acknowledged, we stopped the operator, restarted it and resumed the original run in Rust. Both uses of `Ctrl+C` removed the private profile created by this operator.

### When startup fails

The store took over 45 seconds to become ready in [the initial failure](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095529817) for [#2145](https://github.com/hyophyop/qmtl/issues/2145). Separately, the [installation test read a journal before readiness](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8095872694). It now checks `ready` first. The [startup contract](../architecture/architecture.md) and [boundary cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/startup.json) distinguish a busy address, failure to spawn, child exit, incomplete replies and late responses. In a [JVM settings comparison under load](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095807576), both variants timed out twice in eight attempts. We retained the default settings and deadlines.

We also ran [the same build with JDK 26.0.1](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8098591492) once per SDK on a new project. At one-minute load averages of 40.1 and 43.4, `demo` took 6.350 seconds in Python and 6.315 in Rust from command launch to exit. Each applied 20 quotes. This interval includes service startup, submission and shutdown.

In `pairs[].startup` we forced only the storage child to exit early in all four installed combinations. Each local SDK and the external operator for each distributed case reported `questdb / startup_exited`. Both fresh and existing projects kept their previous receipt counts. After reopening the same paths we verified first acceptance for new projects and the same runs and traces for existing ones. See [recovery steps](services.md). Local supervision was tested on POSIX. Startup under heavy load and Windows local launch are outside the assurance here.

## Reopen the same revision

[Training and grading](../contracts/forecast.md) produced nine labels from ten quotes. The last application was at 575ms, model completion at 600ms, decision at 610ms, target at 650ms and label availability at 655ms. At a one-tick spread the rise rate was 2/3. A holding of 3 and target of 8 implied intent for 5 and a proposal for 3 after deducting 2 outstanding. Squared error was 1/9. The revised edition produced 1/3 and 4/9. This example establishes neither actual orders nor predictive performance.

The [first counterexample](https://github.com/hyophyop/qmtl/issues/2140#issuecomment-8092328707) allowed another request ID to change the revision after the check for quote 2 disappeared. In each installed configuration we removed a check, changed it or removed a result. Each fault held four requests covering identical, corrected, extended and mixed conflicting input. No new source row or order appeared. An unaffected subset remained readable. Restoring the evidence exposed the original value on the original run and yielded `source_conflict` for the attempted correction. Loss of both the original and its checks requires a separate backup.

In the [disjoint window counterexample #2141](https://github.com/hyophyop/qmtl/issues/2141#issuecomment-8092870807), another request committed sequence 11 at 650ms and blocked a valid decision at 600ms. For each configuration, `pairs[].source_windows` compares three valid submission orders and six clock conflicts across both boundaries after a restart. A separate refusal at 650ms left the same revision able to produce the score of 2/3 and squared error of 1/9 with the 600ms input. The [service tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_forecast.py) cover restoring evidence at a boundary and isolating a revision with conflicting clocks from an earlier installation.

## Transfer one project

We backed up a local Python project, moved it and fenced the retired path. Rust reconnected to the external service using TLS and retrieved the same data run and 20 effects. After recording O8, separate interruptions of the DAG manager and world service blocked new records until revalidation and fresh operator confirmation. The two interruptions took 0.524s and 0.524s respectively through recheck and resume. Backup, transfer, certificate setup and verification in Rust took 4.749s. The original approval cannot resume activity under transferred custody.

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
| M4 [31d0532a](https://github.com/hyophyop/qmtl/commit/31d0532a3ed8647a9562b51bcfce3cab38d46f32) | 2 | 2.421 | 2.780 |
| M5 [276cfb1a](https://github.com/hyophyop/qmtl/commit/276cfb1a03346feee1f628afe948bfa2067c6011) | 3 | 2.550 | 2.690 |
| M6 [b69f8f60](https://github.com/hyophyop/qmtl/commit/b69f8f60875bac2e01b169100a133881ac3c5920) | 4 | 4.483 | 3.566 |
| V5 [b2cfeedc](https://github.com/hyophyop/qmtl/commit/b2cfeedcb7efde355c6133b972e3efcc0f0e5c96) | 5 | 2.632 | 2.643 |
| V6 [31697ff2](https://github.com/hyophyop/qmtl/commit/31697ff2b5304291f29f6c0d9687ea1fdc7da334) | 6 | 4.879 | 3.504 |

Each source retained the observer's revoked revision 2 on retry and returned revision 3 after regrant. The service rejected each earlier runtime identity. In the separate [kernel replacement control](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8096513182), the kernels from V5 and V6 were byte-identical to the current one and started under the same service code. Distinct kernels were rejected. Inspect `mixed_build`, `kernel_replacement` and `permission` separately in each file under `upgrade/`.

Existing M5, M6, V5 and V6 recordings retained a reservation of one and blocked new commands on build mismatch. M6, V5 and V6 also preserved account stops, late fills and U0 after statement correction. V5 and V6 retained the three study receipts and references across fitting, forecasting and grading, a score of 2/3, an error of 1/9 and zero study orders. These trials do not establish migration from every prior version or support downgrades.

TLS reconnection from a Linux 7.0.14 aarch64 guest on Docker Desktop took 373.16ms in Python and 283.52ms in Rust. Five external services and the forecast results survived. In a separate sender trial we preserved an independent journal while destroying the sender and temporary storage. It took 0.559 seconds from the start of dispatch until the replacement confirmed the digest. The previous epoch was rejected. Recovery required reconciliation with ten reserved, zero available and zero resends. The control without independent evidence required `recovery_required`. Both kernels ran on one physical machine.

## Support by load

**Both plans requiring 5ms processing or host recovery were held in normal and incident tests across all four configurations.** On the same B1 graph and account, `limit` returned `unmatched_scope`. The `host` plan also returned `unverified_host`. The separate load trials below cannot grant authority to a running project.

### Kernel and queue

We compared [predeclared criteria](replay.md) and [M5 inputs, commands and decisions](latency.md). Measurements used `-O1`, `+RTS -T -N2` and the same host’s monotonic clock, including instrumentation and logging. This was a shared machine. One, five and fifteen minute host load averages at the start of forward, reverse and operation trials were 50.5 / 41.8 / 64.8 · 25.4 / 38.4 / 53.6 · 9.8 / 18.2 / 37.7 respectively. `direct` uses the predefined graph. `python` and `rust` use declarations read from the respective SDK during preparation. All three process events in the same Haskell kernel. These observations cannot rank languages or placements.

Across 61 runs in the [load archive](https://github.com/hyophyop/qmtl/tree/next/verification/m7-product/load), 37,434 inputs and 4,637 expected command records matched. Totals include repeated replays of the same history. Receipt, handoff and completion counts and order matched, with no first divergence, missing command or duplicate command. We assess consumers separately. B1 allowed 5ms each for queue wait and a single action, 8ms for a replacement and zero misses. Burst recovery was due within one second after regular arrivals resumed. Unassessed runs include ingress alone, B on market files and the registered operation.

| Group | Runs | Inputs | Commands | Internal pass / fail / unassessed | Wait misses | Peak waiting | Recovered / tested |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `first` | 36 | 27,743 | 4,570 | 9 / 22 / 5 | 7,296 | 1,013 | 6 / 6 |
| `reverse` | 17 | 8,083 | 59 | 6 / 10 / 1 | 30 | 2 | — |
| `operation` | 8 | 1,608 | 8 | 4 / 0 / 4 | 0 | 2 | — |

The next table shows selected forward paths. Timing starts at scheduled expiry for timers and receipt for other actions. It ends at decision or the final required byte. Drain runs from the last receipt to final completion. Sends show misses / required. Normal traffic has 200 inputs at 50ms intervals. In `stress-commands`, 1,500 of 2,000 inputs spaced 1ms apart require actions.

| Path | Actions | p99 ms | Misses | Sends | Wait misses | Peak waiting | Drain ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `normal-direct` | 200 | 1.917 | 0 | 0 / 1 | 0 | 1 | 0.145 |
| `normal-python` | 200 | 1.434 | 2 | 0 / 1 | 1 | 1 | 0.119 |
| `normal-rust` | 200 | 0.361 | 0 | 0 / 1 | 0 | 1 | 0.129 |
| `stress-queue-150000` | 140 | 178.913 | 83 | 1 / 1 | 82 | 82 | 0.144 |
| `stress-ring-150000` | 140 | 157.285 | 84 | 1 / 1 | 83 | 82 | 3.095 |
| `stress-commands` | 1,500 | 12.126 | 37 | 37 / 1,500 | 41 | 25 | 0.312 |
| `market-peak.book_ticker.0` | 11,197 | 154.560 | 6,371 | 0 / 0 | 6,350 | 1,013 | 12.826 |

- With 80 simultaneous inputs, 60 subsequent inputs and a 150ms consumer pause, queue and ring recovery took 129.206ms and 105.021ms respectively. Recovery preserves earlier misses in the count.
- We replayed [four ten-second captures](https://github.com/hyophyop/qmtl/blob/next/verification/m7-market.json) separately with 11,197, 354, 308 and 261 rows. Inventory was at its limit with no commands. The largest file had p99.9 of 159.364ms. The comparison gives no live deadline. We omit p99.9 below 10,000 samples.
- Each dual-consumer placement covered 1,200 inputs in 60 seconds. Among 72 simulated forward and reverse selections, 36 retained the layout, 0 proposed a switch and 36 held. In 0 cases savings were positive after extra setup and search costs during later windows. We did not change deployed placement.

Following a [missing comparison](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8098904727), we verified every combination of three history lengths, two evaluation lengths, three spike counts and two estimators once in each order. In `index.json` under `evidence.placements`, `late` counts selected layouts with any deadline miss by A, B or their queue during the later windows with both consumers present. Each combination counts once. Holds are outside the denominator. These policies share inputs, so the counts cannot estimate independent failure rates.

| Run | Keep | Proposed switch | Hold | Later misses / evaluated | Positive net savings |
| --- | ---: | ---: | ---: | ---: | ---: |
| `first` | 12 | 0 | 24 | 12 / 12 | 0 |
| `reverse` | 24 | 0 | 12 | 0 / 24 | 0 |

### First late input

`reverse` reverses the order of test paths. Input order stays the same in each run. The table shows the first action to exceed 5ms under normal B1 load and the total misses in its run. Input indices start at zero. Read, decision and completion are cumulative milliseconds since receipt of that input. `O8` completes with the last required byte of a new command. `none` ends at the decision because no command is required. Inspect `samples` in `load/{group}/normal-{path}.json.gz`.

| Group and path | Misses / total | First index | Command | Read | Decision | Completion |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| `first/normal-direct` | 0 / 200 | — | — | — | — | — |
| `first/normal-python` | 2 / 200 | 104 | `none` | 4.325 | 7.736 | 7.736 |
| `first/normal-rust` | 0 / 200 | — | — | — | — | — |
| `reverse/normal-direct` | 0 / 200 | — | — | — | — | — |
| `reverse/normal-python` | 0 / 200 | — | — | — | — | — |
| `reverse/normal-rust` | 0 / 200 | — | — | — | — | — |

In the forward Python path the worker read input 104 at 4.325ms, finished decoding at 7.714ms and decided at 7.736ms. Input 105 already took 7.519ms to reach the reader and 7.601ms to decide. Neither required a command. In the reverse run, the same inputs took 0.082ms and 0.088ms to reach a decision. This locates the late stages. It does not isolate the contributions of host contention, scheduling or call cost. A dash marks a run with no misses.

### Time through observation logging

Inputs without a command still incur measurement and logging costs. Of the same 1,200 inputs, **66** exceeded 5ms from receipt to consumer `end` after writing the log and finishing any dispatch. The worker emits its statistics afterwards. Two actions missed their deadlines. The last two columns overlap, so do not add them. Even a log for an input without a command can delay later work. Synchronization and crash recovery for the account store are measured separately below.

| Run and path | Consumer end p99 ms | Max ms | End over 5ms | Action misses |
| --- | ---: | ---: | ---: | ---: |
| `first/normal-direct` | 5.431 | 6.580 | 3 / 200 | 0 / 200 |
| `first/normal-python` | 7.719 | 9.712 | 6 / 200 | 2 / 200 |
| `first/normal-rust` | 4.834 | 6.209 | 1 / 200 | 0 / 200 |
| `reverse/normal-direct` | 6.482 | 8.767 | 11 / 200 | 0 / 200 |
| `reverse/normal-python` | 9.808 | 11.325 | 18 / 200 | 0 / 200 |
| `reverse/normal-rust` | 17.175 | 28.440 | 27 / 200 | 0 / 200 |

### Account records and dispatch interruption

Four synthetic paths ran 128 times each per sink. This separate serial measurement includes spending authority, ledger changes and record synchronization. Under the default setting, each file and local socket trial covered 1,408 required dispatch decisions and 1,664 commands with zero missing, incomplete or extra transmissions. Times are in ms. Two replacement subtypes and reservation conflicts among rejections overlap their parent counts. Withdrawal requires blocking dispatch.

| Action | Per sink | File p50 / p99 | Misses | Socket p50 / p99 | Misses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Required dispatch | 1,408 | 15.023 / 46.111 | 1,355 | 14.982 / 47.921 | 1,374 |
| New | 512 | 15.579 / 32.863 | 512 | 15.526 / 34.043 | 512 |
| Amend | 256 | 10.387 / 25.263 | 256 | 10.262 / 19.368 | 256 |
| Cancel | 256 | 5.209 / 13.969 | 203 | 5.292 / 10.134 | 222 |
| Replace | 256 | 38.991 / 56.718 | 256 | 39.077 / 59.797 | 256 |
| After finality | 128 | 41.090 / 80.530 | 128 | 41.028 / 74.958 | 128 |
| Overlapping obligations | 128 | 20.833 / 41.433 | 128 | 20.891 / 42.052 | 128 |
| Hedge | 128 | 15.448 / 25.932 | 128 | 15.508 / 26.293 | 128 |
| No order | 512 | 5.133 / 9.676 | 387 | 5.158 / 10.614 | 410 |
| Rejected | 640 | 10.566 / 30.546 | 640 | 10.439 / 25.167 | 640 |
| Reservation conflict | 512 | 5.207 / 10.312 | 416 | 5.208 / 9.455 | 415 |
| Withdrawal block | 128 | 20.099 / 36.947 | 128 | 20.134 / 42.359 | 128 |

A separate sample crossed default synchronization with a process-failure-only candidate for 32 cycles in predeclared order. The denominator counts every decision that must produce a dispatch.

| Sink | Policy | Misses / required | p50 ms | p99 ms |
| --- | --- | ---: | ---: | ---: |
| `record` | `full` | 688 / 704 | 15.792 | 47.979 |
| `record` | `process_wal` | 1 / 704 | 0.663 | 2.359 |
| `socket` | `full` | 693 / 704 | 15.687 | 47.134 |
| `socket` | `process_wal` | 1 / 704 | 0.627 | 2.431 |

We retained the default. Halting the sender before the first byte, after a partial write or after acceptance with a lost reply led to zero resends. Rechecking during preparation held eleven cases and let only the unchanged case proceed. Among 3,072 separate budget trials, delegated contention for the final capacity granted one request and rejected one in each of 256 trials. Unused delegated capacity unavailable to another consumer summed to 1,280 units. Simulated budget return times exclude actual venue effects and fills.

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

## Send less data for the same records

For [#2142](https://github.com/hyophyop/qmtl/issues/2142), A is [75c377d1](https://github.com/hyophyop/qmtl/commit/75c377d1) and B is [c4da3415](https://github.com/hyophyop/qmtl/commit/c4da3415). Each comparison repeated the [A B B A order](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_continuation.json) eight times. Dispatch used the same four paths for files and local sockets with default `FULL` synchronization. A local Python session completed training, forecasting and grading, then performed lookup, resume and trace on each run. Check timing, records and bytes in `cost/raw.json.gz` and `cost/observed.json`.

- A replayed the dispatch journal twice per event. B advances by one event when the position and every entry match the previous commit. A change, restart or failure requires replay. Both builds check authorization and reservations.
- B reads a confirmed study by identity and digest. The Gateway checks the result against the original submission and assembles the trace. Each request checks the current subject and policy, sources and parent runs.

We measured internal transfers separately from timing. The kernel pipe covers 79 events once in both directions including line breaks, excluding setup and verification. Study traffic covers Gateway–DAG request and response bodies for nine calls. It excludes HTTP headers, TLS and other connections.

| Boundary | Build | Round trips | Request B | Response B | Total B |
| --- | --- | ---: | ---: | ---: | ---: |
| Kernel pipe | A | 158 | 245,693 | 352,334 | 598,027 |
| Kernel pipe | B | 79 | 14,165 | 23,162 | 37,327 |
| Study bodies | A | 9 | 7,569 | 6,913 | 14,482 |
| Study bodies | B | 9 | 1,773 | 4,287 | 6,060 |
| Permission HTTP | A | 36 | 14,290 | 9,610 | 23,900 |
| Permission HTTP | B | 36 | 14,290 | 8,278 | 22,568 |

We measured [permission checks](../architecture/architecture.md) separately in the order used by the two internal readers. We compared the subject and action in all 36 checks corresponding to the nine calls. These counts include the HTTP request line, status line, headers and bodies. They exclude TCP headers and handshake packets. With both idle slots available, A opened 36 connections and B opened 2. With both slots occupied in B, every additional request completed on its own connection. Each check obtained a fresh decision and response.

After [two transfer experiments](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098437957), we left buffering unchanged and removed the server version header from JSON replies. Request logging, date, content type and length stayed in place. The difference in the table is 37 bytes per reply, or 1,332 bytes overall.

The table uses ms from `perf_counter_ns`. The final column counts cycles with a lower median in B. One-minute load averages at block start ranged from 35.7–44.2 for dispatch and 33.8–33.8 for studies. Alternating the order reduces order effects on a shared host. These measurements do not isolate individual changes.

| Interval | Samples per build | A p50 / p99 | B p50 / p99 | Lower median in B |
| --- | ---: | ---: | ---: | ---: |
| Journal event | 2,528 | 5.991 / 16.677 | 5.072 / 11.884 | 8 / 8 |
| Episode drain | 128 | 122.608 / 382.132 | 103.088 / 164.366 | 8 / 8 |
| Including setup and checks | 128 | 183.477 / 443.649 | 162.968 / 265.083 | 8 / 8 |
| SDK call | 144 | 3.980 / 8.196 | 2.955 / 6.510 | 8 / 8 |
| SDK burst of nine | 16 | 36.216 / 47.967 | 27.974 / 33.809 | 8 / 8 |

An event spans entry through commit or the last command byte. Episode drain spans readiness through the last event. Setup and checks also include journal creation, reading the sink, replay and duplicate keys. SDK timing covers each call to return and the first call to the ninth return. With 16 bursts p99 is the observed maximum.

Inputs, all decisions and 139,072 bytes across 416 commands at the sinks matched. Episode and event p50 and p99 fell in B on this sample. The maximum event fell from 163.145ms to 43.167ms. The table shows required decisions per sink. A completed transfer may still miss its deadline.

| Build | Sink | Required | Unissued | Unfinished | Missed deadline |
| --- | --- | ---: | ---: | ---: | ---: |
| A | record | 176 | 0 | 0 | 176 |
| A | socket | 176 | 0 | 0 | 176 |
| B | record | 176 | 0 | 0 | 169 |
| B | socket | 176 | 0 | 0 | 168 |

### Separate SDK session comparison

SDK p99 rose in the [earlier candidate and follow-up plan](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8095299082). To check this finding we ran eight additional fresh projects per build, separate from the first comparison above. Each pair retained eight A·B·B·A cycles and the same operation order. The verifier checks project identities and measurement times for overlap in `cost/repeat.json.gz`. SDK calls had no specified deadline. Startup and preparation were outside these intervals.

One-minute load averages ranged from 32.5–39.1. `call_ns` covers all calls and `drain_ns` covers a burst of nine. All rows are in ms. The last column counts the session pairs out of eight in which B had a lower p50 and p99 respectively. Displayed quantiles pool the underlying observations across pairs.

| Interval | Samples per build | A p50 / p99 | B p50 / p99 | Pairs lower in B p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `call_ns` | 1,152 | 5.194 / 15.870 | 3.832 / 10.056 | 8 / 6 |
| `drain_ns` | 128 | 50.254 / 99.020 | 37.276 / 82.823 | 8 / 7 |
| `lookup` | 384 | 5.255 / 15.677 | 3.918 / 10.567 | 8 / 6 |
| `resume` | 384 | 5.107 / 21.111 | 3.757 / 9.264 | 8 / 8 |
| `trace` | 384 | 5.194 / 16.065 | 3.882 / 9.856 | 8 / 6 |

The median fell in all eight extra pairs for both calls and bursts. The p99 fell in six pairs for calls and seven for bursts. The pooled p99 also fell for each of lookup, resume and trace. The [previous candidate](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098056336) showed reversals between sessions. These results give no deadline guarantee or predicted improvement on another host.

### Additional dispatch episodes

After [episode p99 rose in an earlier build](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098281292), we measured another eight pairs in the same order with the same synchronization. All episodes in `cost/dispatch.json.gz` began after the first comparison. Each pair had to match on inputs, decisions, bytes and synchronization before we pooled the original timings. One-minute load averages ranged over 7.4–67.1. The p50 and p99 values are in ms. The final column counts pairs where each quantile fell.

| Interval | Per build | A p50 / p99 | B p50 / p99 | Pairs lower in B p50 / p99 |
| --- | ---: | ---: | ---: | ---: |
| `drain_ns` | 1,024 | 153.546 / 337.555 | 144.282 / 320.675 | 8 / 5 |
| `event_ns` | 20,224 | 7.715 / 23.706 | 6.465 / 20.756 | 8 / 5 |
| `verified_ns` | 1,024 | 225.102 / 478.015 | 212.033 / 430.748 | 8 / 5 |

| Build | Sink | Required | Unissued | Unfinished | Late |
| --- | --- | ---: | ---: | ---: | ---: |
| A | record | 1408 | 0 | 0 | 1407 |
| A | socket | 1408 | 0 | 0 | 1407 |
| B | record | 1408 | 0 | 0 | 1381 |
| B | socket | 1408 | 0 | 0 | 1384 |

The pooled median and p99 fell in all three intervals. The maximum single event rose from 78.981ms to 197.818ms. In `cost/dispatch.json.gz`, zero-based session 1, block 14, `withdrawn`, `socket`, the fifth event was a quote for X. This maximum in B spans entry through record confirmation, with no command sent. The sample does not isolate the cause of the wait. The maximum episode took 798.849ms in A and 531.570ms in B. In B, 2,765 of 2,816 required decisions missed their deadlines. Plans requiring 5ms service remain on hold under these conditions.

In a [separate diagnostic](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098580216), database transaction exit took 80.76% of the candidate's total caller time in `Journal.apply`. Kernel calls took 14.70% and checking all persisted records took 1.33%. Transaction exit includes waiting. We kept synchronization and all record comparisons before authorizing a send. The 128 episodes with these additional probes are separate from the tables above.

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
git worktree add --detach "$out/source" c4da3415fc9f5cce23ae3113a7011127cc19606b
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
