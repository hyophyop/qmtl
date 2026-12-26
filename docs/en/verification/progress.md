# Implementation and verification record

The [roadmap](../roadmap.md) defines acceptance and the [coverage table](../architecture/implementation_traceability.md) links rules to code and tests. Results below apply to the stated stage. Check [PRs into next](https://github.com/hyophyop/qmtl/pulls?q=is%3Apr+base%3Anext) for integration status.

## Resuming work

```sh
git fetch origin next codex/next-core
git log --left-right --oneline origin/next...origin/codex/next-core
gh pr list --base next --state all --limit 10
gh issue list --state open --limit 100 --json number,title,milestone
gh run list --branch codex/next-core --limit 5
bash scripts/run_ci_local.sh
```

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) first. Repeat checks for new builds.

## M1 · Core and time

Commit 6d1d4fb6 fixed inputs and the [change-impact panel](https://github.com/hyophyop/qmtl/blob/6d1d4fb6/contracts/d3-impact.json). Tests exercised [time selection](../architecture/time.md) and observation types in fbc3276a. Follow D3 through the [decision record](../design/README.md), [graph](../architecture/computation.md) and [strategy declaration](../architecture/sdk.md) for reuse and SDK impact.

| Run | Results and limits |
| --- | --- |
| `cabal test contracts --test-show-details=direct` | 20/20 at both 50ms and one second. Distinguished missing, reversed and repeated 7, restart, overlap at 12 and 13, missing 14 and conflicting content. Q41 rejects the same five ticks from Q42. Only veto conditions were checked before dispatch. |
| D3 | Passed six cuts × two policies, 13 additional cases and 2 × 2,500 properties with seed 2125. Missing receipt and non-final evidence give separate reasons. Closures use the supplied calendar. Calendar providers remain outside the test. |
| `uv run --locked python scripts/replay_history.py` | Requires full Git history. Isolated the Kafka conversion, cache and skip branch at 1fd37df7. After applying 1 at 1700000000000ms, the first difference was 2 at +50ms. Old branch 1/20, current 20/20. Both 20/20 at one second. This intentionally removes second-bucket gap detection from per-event decisions. |
| `bash scripts/check_language.sh` | Recompiled the [language controls](assurance.md) for GHC and Rust. A valid core input passed. Both direct and `coerce` mixing of different cut markers failed. External results undergo runtime source, content, build, port and revision checks. |

### Costs and counterexamples

The 2026-12-26 run used macOS arm64, GHC 9.14.1, LiquidHaskell 0.9.14.1.2, Z3 5.5.0 and rustc 1.100.1. `uv run --locked python scripts/check_d3.py` mutates temporary copies of the actual source, separating contract and code changes. Each check has 30 seconds. A timeout or unexpected diagnostic fails the check.

| Comparison | First attempt | After feedback |
| --- | --- | --- |
| Python and Haskell properties on the same inputs | Each found 4/5 faults across 1,066 inputs and missed 1/5. They caught ignored receipt, queued input, exclusive upper bound and blanket rejection. | Adding the witness for an injected rejection only at 86,400,000ms gives 5/5. The candidate functions differ across languages. |
| Refinements on the same Haskell function | Rejected all 5/5 faulty implementations that GHC accepted. The valid function passed. | Keep the equivalence for eligibility and the pairwise maximum. Calendar generation, conversion, list traversal, external facts and execution time remain outside the proof. |
| Weak specification and empty precondition | Both faulty specifications returned `SAFE` on valid code. Checking the function alone missed 2/2. | Independent calls require expiration at 62,001ms and acceptance at 62,000ms. The valid specification passes and both variants fail. |

The initial eight builds totaled 0.0017s for the Python predicate, 8.42s for GHC builds, 3.85s for Haskell processes including I/O and 48.21s for plugin rechecks. These cover different intervals and cannot compare language throughput. Tools were preinstalled. Initial eligibility and maximum specifications passed on the first attempt. We added two call-site witnesses and fixed handling of empty stdout in the compiler harness. Dependency setup and human writing and review time were not timed separately. These results support targeted proofs only.

### Change impact and moved pages

`uv run --locked python -m scripts.check_d3_impact` models an exclusive upper bound on 14 preselected review items and 10 controls. Direct links missed 10 and added 2 unnecessary files (0.71ms). Adding rule-specific code, tests and translations missed 2 and added 4 (10.3ms). SDK and assurance impact required manual review. The same author fixed the panel. Human review speed and independent reviewer agreement were not measured. The first difference is additional case 2. The previous case is default unavailability at the same cut. With 62s fallback the implementation and approved rule select A while the exclusive variant is unavailable. Cases 2, 9 and 13 change.

The old NodeID formula and sorted dependencies cannot recover named ports and read authority. Old DAG and NodeID guides point to the [five identity criteria](../architecture/computation.md). Automation and workflow guides lead to the [product lifecycle](../contracts/core_loop.md). Drafts, archived paths and earlier completion flags provide no current support evidence. In the [two applications of one fill](../architecture/architecture.md), fee correction requires checking [ledger attribution](../architecture/portfolio.md). Changes to simultaneous cross-market order require checking observation, strategy transitions and [replay traces](replay.md).

## M2 · Data services in both modes

The [service test and setup](services.md) start from independent inputs c621071d and implementation 624f32e1. [#2107](https://github.com/hyophyop/qmtl/issues/2107) and [#2109](https://github.com/hyophyop/qmtl/issues/2109) cover both modes on one host. Five service tests passed on macOS arm64, Python 3.11, JDK 26 and QuestDB 9.4.3. Delaying row 12 left publication at 13 and contiguous history at 11. Repair yielded cut 13, two overlaps, 20 spreads and 18 means. Closing before reading a response and forcing a Gateway restart recovered the same receipt and one subscription. Tests also covered denied access, event, world and storage outages and cleanup after startup failure.

## M3 · First run and recovery with both installed SDKs

Use the [installation and examples](../getting_started.md) and `bash scripts/check_install.sh`. Implementation 42b887b4 was compared with independent [first-run](../contracts/first_run.md) inputs. These are elapsed times from a single debug run on 2026-12-26 with macOS 26.5.2 arm64, Python 3.11.18, Java 26 and rustc 1.100.1. Building the archives, toolchain installation and dependency downloads are excluded. The clients shared one installation and ran sequentially in new projects.

| Interval | Python | Rust |
| --- | --- | --- |
| Wheel installation and Rust client preparation | 0.68s for a fresh environment and the wheel | Additional 18.69s for an offline build in a new target directory and copying the binaries |
| Just after client launch to first visible mean | 5.72s | 6.14s |
| First denied request to reason and remedy | 2.34ms | 7.45ms |
| Continuous history cut and final applied position | 5 → 20 | 6 → 20 |

For cumulative time, the SDKs from 51e3bbd2 were installed in separate fresh paths, one run each. Prepare the packages using `bash scripts/check_install.sh` and `uv run --locked python scripts/build_research_wheel.py`, then run `uv run --locked python -m scripts.time_first_run`. Another CI run was in progress during this measurement.

| From independent installation start | Installed | First mean | First promotion denial reason |
| --- | ---: | ---: | ---: |
| Python | 0.435s | 7.276s | 7.281s |
| Rust and common runtime | 25.087s | 32.936s | 32.949s |

A separate source tree verified the documented module digest, kernel and wheel build, Cargo installation and matching receipts and results for `demo`, `lookup` and `resume` in both clients. Two runtimes are required after installation, Python and Java. There were zero manual local address, permission or backfill steps. Source retrieval and packaging are excluded from the cumulative values. Rust installation includes compiling its package.

Both guided pairs gave cut 13, duplicates 12 and 13, 20 spreads and 18 means. Mean 14 was 3 ticks. Binding X during delayed storage of 12 was followed by actual HTTP response loss, Gateway restart, a competing stream and retry. The original request, run and X were recovered with one subscription. After a missing 14 held acknowledgement at 13, DAG Manager was stopped and reads revoked. Restart held at 13 until permission returned, then reached 20. Separate cases covered conflicting 13, missing and ambiguous inputs, unsupported IR and event service outage and recovery.

Both SDKs were cancelled during and after startup. Reopening one of two async sessions in each SDK preserved the other session and caller's loop. Python submitted to operator services and Rust reconnected to the same result with all five processes retained. The `--control` rehearsal endpoint opens only for an explicit local socket in an owner-only directory. Ordinary Gateway credentials cannot inject faults.

An early Linux branch check failed the assumption that the Rust continuous cut was below 20. History readiness and host load vary. Record the natural cut and elapsed times. A separate trial delays only QuestDB writes after 6 and keeps publication running. Subscribe after at least 8 publications, verify history 1–6 and delivery 5–20, observe 20 published with 6 stored, then restore storage and verify cut 20 for a new reader.

These results cover the sample and installation environment. They do not qualify strategy deadlines, host loss or live authority. M4 checks all four combinations in [#2110](https://github.com/hyophyop/qmtl/issues/2110), external connections, storage and ownership generations.
