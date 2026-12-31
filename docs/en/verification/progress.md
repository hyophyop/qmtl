# Implementation and verification record

The [roadmap](../roadmap.md) defines acceptance and the [coverage table](../architecture/implementation_traceability.md) links rules to code and tests. Results below apply to the stated stage. Check [PRs into next](https://github.com/hyophyop/qmtl/pulls?q=is%3Apr+base%3Anext) for integration status.

The [design audit](design_audit.md) separates implementation gaps and verification work for M47–M56.

Run `uv run --locked python -m scripts.roadmap_status --design-only --audit` to check the [design audit](design_audit.md) offline without Git history. The [archive](https://github.com/hyophyop/qmtl/blob/next/verification/m46-design-audit/initial.json) links the 42 `partial` IDs at [M46](https://github.com/hyophyop/qmtl/commit/d4c2fd54c30bc8ded93f80bd25535c74981d23f7) to the [initial](https://github.com/hyophyop/qmtl/commit/28360ea080e8af706b7987cfbd26b29639917303) classification, milestone, issue, design document and code path. The report stops before producing totals if those links change, even in both languages together. The [examples](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_audit.json) permit changes in row order and wording. The [#2258 correction](https://github.com/hyophyop/qmtl/issues/2258) preserves the initial finding. Current status comes from the checked out table.

## Resuming work

Start on `next` or its development branch. The repository default points elsewhere. This read-only query compares both roadmaps with GitHub. Check open issues, unchecked items on closed issues, unresolved PR reviews and differences between milestones and the documents. `--json` includes the latest comment for completed issues and full merge commit IDs. Each stage links to the evidence collected at that revision.

`uv run --locked python -m scripts.roadmap_status --design-only` validates both local coverage tables and their referenced paths, then lists rule IDs by status. It runs without GitHub. Check milestone completion and design coverage separately.

```sh
git status --short --branch
git fetch origin next codex/next-core
uv run --locked python -m scripts.roadmap_status
git ls-remote --heads origin 'codex/m*'
gh run list --limit 10
git log --left-right --oneline origin/next...origin/codex/next-core
gh pr list --base next --state all --limit 10
gh issue list --state open --limit 100 --json number,title,milestone
gh run list --branch codex/next-core --limit 5
bash scripts/run_ci_local.sh
```

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) first. Repeat checks for new builds.

### Checking integration history

See the [history checks and reproduction steps](roadmap_history.md) for [M40](../roadmap.md#m40) examples. The [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_history.json) follow these rules.

- For each milestone compare the PR, merge commit and evidence document in the Korean and English tables. Both documents must exist at matching relative paths. The PR must have merged `codex/next-core` into `next` for that milestone. The displayed number and short commit ID must match the links.
- An open stage without a merge is in progress. A merge may be awaiting its record. Flag missing, duplicate or inconsistent records for closed stages. Show the stage and reason for each discrepancy in text and JSON. Check PR and issue states, CI and design coverage independently.
- Check whether each merge is reachable from the local `HEAD` and the two tips reported by GitHub, `next` and `codex/next-core`. A tip includes itself. A complete history can establish absence. Report unknown if a tip is unavailable or a shallow boundary could hide the merge. An archive without Git history still allows comparisons of documents and PRs. This check does not verify working tree edits.
- A GitHub milestone title starting with a whitespace-delimited word consisting of `M` and a positive decimal number without leading zeros identifies a stage. Show its number, stage and state if the stage and milestone number are missing as a pair from the local roadmap, even when it has no open issues. Use the updated roadmap containing that stage for detailed checks.
- Read GitHub status once. The command never switches branches or downloads Git objects. Run the `git fetch` step above and check again if newer history is needed.
- As in the [review cases](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_reviews.json), fetch first-comment links in batches only for reviews that were unresolved in the initial response. That response determines status. With no outstanding reviews there is no additional request.
- Check both the review thread ID and the PR. Keep the original PR URL if the thread was resolved in the meantime, belongs to another PR or lacks a readable comment. Keep one entry per thread in the original order in `unresolved`. If detail links are missing, report their count in `unlinked`.
- If the status query fails or any list is partial, exit with an error and print no report. If only detail links are unavailable, keep showing the status and original PR. Check again after connectivity or query capacity is restored.

### Milestone history

| Stage | PR merged into `next` | Merge commit | Evidence |
| --- | --- | --- | --- |
| M1 | [#2132](https://github.com/hyophyop/qmtl/pull/2132) | [1cd3bab6](https://github.com/hyophyop/qmtl/commit/1cd3bab6e05d7df5580be954dce141e0556a3032) | [Completed bars and proof costs](assurance.md) |
| M2 | [#2133](https://github.com/hyophyop/qmtl/pull/2133) | [79b25437](https://github.com/hyophyop/qmtl/commit/79b2543783e5e3ce7c1869c8762c5cb57eded646) | [Both execution modes](services.md) |
| M3 | [#2134](https://github.com/hyophyop/qmtl/pull/2134) | [26c588a0](https://github.com/hyophyop/qmtl/commit/26c588a04b331bc75605d4a416fdc3caa75f3ed1) | [Two DAGs and recovery](../contracts/first_run.md) |
| M4 | [#2135](https://github.com/hyophyop/qmtl/pull/2135) | [31d0532a](https://github.com/hyophyop/qmtl/commit/31d0532a3ed8647a9562b51bcfce3cab38d46f32) | [Storage and failover](services.md) |
| M5 | [#2136](https://github.com/hyophyop/qmtl/pull/2136) | [276cfb1a](https://github.com/hyophyop/qmtl/commit/276cfb1a03346feee1f628afe948bfa2067c6011) | [Deadlines and placement](latency.md) |
| M6 | [#2138](https://github.com/hyophyop/qmtl/pull/2138) | [b69f8f60](https://github.com/hyophyop/qmtl/commit/b69f8f60875bac2e01b169100a133881ac3c5920) | [World ledger and six hypotheses](campaign.md) |
| M7 | [#2151](https://github.com/hyophyop/qmtl/pull/2151) | [fc497900](https://github.com/hyophyop/qmtl/commit/fc497900a21e7e6b2b736f8ee44f324ef6ab45ac) | [Installation and reconciliation](product.md) |
| M8 | [#2164](https://github.com/hyophyop/qmtl/pull/2164) | [e14a7809](https://github.com/hyophyop/qmtl/commit/e14a7809c7e585755c3b20f497b4b42b347f8ea8) | [Valuation and recovery](consistency.md) |
| M9 | [#2165](https://github.com/hyophyop/qmtl/pull/2165) | [2959774c](https://github.com/hyophyop/qmtl/commit/2959774c9fe82e9a9ae11a44b4e7c18328ba82a4) | [Dispatch latency and recovery](dispatch.md) |
| M10 | [#2166](https://github.com/hyophyop/qmtl/pull/2166) | [95b02ca3](https://github.com/hyophyop/qmtl/commit/95b02ca39e9a8484b9ddf871d65e46c0b9f35432) | [Public market data and decision recovery](receiver.md) |
| M11 | [#2175](https://github.com/hyophyop/qmtl/pull/2175) | [ae9a0e7d](https://github.com/hyophyop/qmtl/commit/ae9a0e7d8d0848e109752d554121a3b60eff5ad0) | [Path generations and dispatch latency](network_measurements.md) |
| M12 | [#2176](https://github.com/hyophyop/qmtl/pull/2176) | [878ae111](https://github.com/hyophyop/qmtl/commit/878ae11113b1719d98e2fff08251fb12acd6fa96) | [Mock sending and unresolved reserves](send_paths.md) |
| M13 | [#2177](https://github.com/hyophyop/qmtl/pull/2177) | [7fb35944](https://github.com/hyophyop/qmtl/commit/7fb3594425408b70ede064b24d3bcffbc2976755) | [Channels and path selection](path_experiments.md) |
| M14 | [#2186](https://github.com/hyophyop/qmtl/pull/2186) | [6ddc829f](https://github.com/hyophyop/qmtl/commit/6ddc829f888905c91e3137bc7d4ad040bea9a5d5) | [Quote sessions and acceptance order](dispatch_ordering.md) |
| M15 | [#2187](https://github.com/hyophyop/qmtl/pull/2187) | [6ff6b535](https://github.com/hyophyop/qmtl/commit/6ff6b5353fd2c590c8daca306b6e653275a3e7ee) | [Recording-world submission and recovery](world_submission.md) |
| M16 | [#2188](https://github.com/hyophyop/qmtl/pull/2188) | [69334190](https://github.com/hyophyop/qmtl/commit/69334190d5dae832f3308d1514ffbd5d42d87d63) | [Composition and private state recovery](composition.md) |
| M17 | [#2189](https://github.com/hyophyop/qmtl/pull/2189) | [cc2e4cfc](https://github.com/hyophyop/qmtl/commit/cc2e4cfc361c64acf78009bdcd18f13781e856e9) | [Registered operations and event handlers](operations.md) |
| M18 | [#2192](https://github.com/hyophyop/qmtl/pull/2192) | [fca746e3](https://github.com/hyophyop/qmtl/commit/fca746e3c6a37e994a99bab67218aaf6d1948ac4) | [World capabilities and two-market review](market_review.md) |
| M19 | [#2193](https://github.com/hyophyop/qmtl/pull/2193) | [ad2b974c](https://github.com/hyophyop/qmtl/commit/ad2b974c541b2ecd48c3c972c16abd5b589dae63) | [Editing bars, pairs and signals](event_rules.md) |
| M20 | [#2196](https://github.com/hyophyop/qmtl/pull/2196) | [744f40ad](https://github.com/hyophyop/qmtl/commit/744f40ad97858b09707947896d747a1d5b88c494) | [Quote and fill decisions and state recovery at expiry](reactions.md) |
| M21 | [#2198](https://github.com/hyophyop/qmtl/pull/2198) | [7c0265d2](https://github.com/hyophyop/qmtl/commit/7c0265d2f1e890583755b76a551f66688d8d7435) | [Strategy composition with named inputs and parameters](named_inputs.md) |
| M22 | [#2200](https://github.com/hyophyop/qmtl/pull/2200) | [4708e3d6](https://github.com/hyophyop/qmtl/commit/4708e3d67dea3514c6a345fc5dbc805d83b3b939) | [Sharing identical registered calculations within an event](call_sharing.md) |
| M23 | [#2203](https://github.com/hyophyop/qmtl/pull/2203) | [768196c8](https://github.com/hyophyop/qmtl/commit/768196c822ea13a85ba8eb7966a35941ecd94c20) | [Selecting finalized bars within an explicit age limit](bar_age.md) |
| M24 | [#2205](https://github.com/hyophyop/qmtl/pull/2205) | [ecc67cd7](https://github.com/hyophyop/qmtl/commit/ecc67cd751337a132ab3f779f57d6f5e65ea2500) | [Editing private state and outputs in a saved strategy](state_edit.md) |
| M25 | [#2207](https://github.com/hyophyop/qmtl/pull/2207) | [d823396b](https://github.com/hyophyop/qmtl/commit/d823396bcdb7db57367915adf30634ef2536878d) | [Required strategy features and their first use](feature_sites.md) |
| M26 | [#2210](https://github.com/hyophyop/qmtl/pull/2210) | [f489f3cf](https://github.com/hyophyop/qmtl/commit/f489f3cf441bb5e91f85d6fb44926ac598bac491) | [First differences between two runs of one recording](trace_comparison.md) |
| M27 | [#2214](https://github.com/hyophyop/qmtl/pull/2214) | [784ef47d](https://github.com/hyophyop/qmtl/commit/784ef47d29c119b2d7243da1e637511d3ca72aaf) | [Optional inputs with a reason for missing data](optional_input.md) |
| M28 | [#2216](https://github.com/hyophyop/qmtl/pull/2216) | [c6304141](https://github.com/hyophyop/qmtl/commit/c6304141c55636013624ea25e138b9893abb35b6) | [First decisions and holds on inputs and commands](first_result.md) |
| M29 | [#2219](https://github.com/hyophyop/qmtl/pull/2219) | [8e46f01e](https://github.com/hyophyop/qmtl/commit/8e46f01e73d3850f34d727662595a2a6bcdda793) | [Recovering a receipt after an uncertain request](request_recovery.md) |
| M30 | [#2224](https://github.com/hyophyop/qmtl/pull/2224) | [c69528c7](https://github.com/hyophyop/qmtl/commit/c69528c797dafa8c2fd08325e0062a5e56304075) | [Reading and resuming the accepted run](accepted_run.md) |
| M31 | [#2225](https://github.com/hyophyop/qmtl/pull/2225) | [f2d8c10e](https://github.com/hyophyop/qmtl/commit/f2d8c10e4c66c643b862d3a7b89a0fbfc7b8315b) | [Reopening the original run across sessions](run_reference.md) |
| M32 | [#2226](https://github.com/hyophyop/qmtl/pull/2226) | [7fc5fd2a](https://github.com/hyophyop/qmtl/commit/7fc5fd2a60f3ac4d004615832abb8afe732bef89) | [Checking authoring and recovery with installed clients](portable_authoring.md) |
| M33 | [#2227](https://github.com/hyophyop/qmtl/pull/2227) | [26121634](https://github.com/hyophyop/qmtl/commit/261216347af0d4ca577ad12606bf228250de2092) | [Strategy state in ticks and lots](amount_state.md) |
| M34 | [#2228](https://github.com/hyophyop/qmtl/pull/2228) | [c35f1d04](https://github.com/hyophyop/qmtl/commit/c35f1d04d0bab9d1395af312729bb8f5ab620b8c) | [Deadlines for waiting on an accepted run](wait_deadline.md) |
| M35 | [#2229](https://github.com/hyophyop/qmtl/pull/2229) | [40781a27](https://github.com/hyophyop/qmtl/commit/40781a27e82c2f2f22debbc4b3acc07d4d76ab0f) | [Consistent stages and completion of accepted runs](run_progress.md) |
| M36 | [#2230](https://github.com/hyophyop/qmtl/pull/2230) | [3b3daeb7](https://github.com/hyophyop/qmtl/commit/3b3daeb790fc55af7db4fca45f8df616e31da052) | [Reusing closed-bar targets and two-market changes](event_outputs.md) |
| M37 | [#2231](https://github.com/hyophyop/qmtl/pull/2231) | [62d46bd0](https://github.com/hyophyop/qmtl/commit/62d46bd0046209be42ada2efed2bf7c4b0c2d7f6) | [Rebinding market roles in both SDKs](market_roles.md) |
| M38 | [#2233](https://github.com/hyophyop/qmtl/pull/2233) | [0594f3a2](https://github.com/hyophyop/qmtl/commit/0594f3a25b3f075a89f4f450e6a87025cf05c06f) | [Checking per-row commands in evaluation and simulation](run_commands.md) |
| M39 | [#2235](https://github.com/hyophyop/qmtl/pull/2235) | [c54b8f8a](https://github.com/hyophyop/qmtl/commit/c54b8f8a6cf9ee79233919463c02df0fb0ac98c0) | [Running the strategy authoring guide from the beginning](authoring_guide.md) |
| M40 | [#2236](https://github.com/hyophyop/qmtl/pull/2236) | [2ca83bde](https://github.com/hyophyop/qmtl/commit/2ca83bdecf483ee590cfabd18ccb12c251b670d8) | [Checking integration history when resuming work](roadmap_history.md) |
| M41 | [#2237](https://github.com/hyophyop/qmtl/pull/2237) | [c9de8712](https://github.com/hyophyop/qmtl/commit/c9de871237d5fe887999f338b13acb0c73fa840e) | [Checking names and semantics in registered operations](operation_bindings.md) |
| M42 | [#2240](https://github.com/hyophyop/qmtl/pull/2240) | [c92e7e5e](https://github.com/hyophyop/qmtl/commit/c92e7e5e1995426554c25313c1f41fdf449ec43e) | [Roadmap query costs and recovery of unresolved reviews](roadmap_reviews.md) |
| M43 | [#2242](https://github.com/hyophyop/qmtl/pull/2242) | [981c49d1](https://github.com/hyophyop/qmtl/commit/981c49d116f4cdd9703aa37fc3aeb5a14dd45f6a) | [Checking every recorded row and its private state](run_rows.md) |
| M44 | [#2244](https://github.com/hyophyop/qmtl/pull/2244) | [832dce5a](https://github.com/hyophyop/qmtl/commit/832dce5a32fe52f4ea98aa6e3e5fbd56a75da9f2) | [Checking private state versions and initial values in recorded comparisons](comparison_state.md) |
| M45 | [#2245](https://github.com/hyophyop/qmtl/pull/2245) | [e656562e](https://github.com/hyophyop/qmtl/commit/e656562ed5162c578285faaa8a51fd6c554c3db3) | [Checking the first attempt and observed interval in run summaries](summary_observations.md) |
| M46 | [#2247](https://github.com/hyophyop/qmtl/pull/2247) | [752df6e0](https://github.com/hyophyop/qmtl/commit/752df6e04bb6aefc0faca4532a9da0083fdcabf5) | [Checking campaign summaries against the account ledger](recording_summary.md) |
| M47 | [#2269](https://github.com/hyophyop/qmtl/pull/2269) | [ba5f46d8](https://github.com/hyophyop/qmtl/commit/ba5f46d8c9cf57287a3c2d8009d1b6ac75b97977) | [Causality of forecast inputs and decisions](design_results.md) |
| M48 | [#2270](https://github.com/hyophyop/qmtl/pull/2270) | [e3adf021](https://github.com/hyophyop/qmtl/commit/e3adf021928c9a1b5d98453880ea0ee3a456f4a0) | [Signed targets and per-slot order plans](design_results.md) |
| M49 | [#2271](https://github.com/hyophyop/qmtl/pull/2271) | [c7689f74](https://github.com/hyophyop/qmtl/commit/c7689f7448b0830c731e482ba70f08b06e70b9aa) | [Dynamic discovery and multi-source handoff](design_results.md) |
| M50 | [#2272](https://github.com/hyophyop/qmtl/pull/2272) | [ea4786aa](https://github.com/hyophyop/qmtl/commit/ea4786aa7ac6e6d5a442957f322b9fbd0abb037a) | [Sharing and placement changes by consumer](design_results.md) |
| M51 | [#2275](https://github.com/hyophyop/qmtl/pull/2275) | [ba94c32e](https://github.com/hyophyop/qmtl/commit/ba94c32eae0230e434b3554dc20ede07ee9fefba) | [Account reservations and execution boundaries](design_results.md) |
| M52 | [#2276](https://github.com/hyophyop/qmtl/pull/2276) | [a0d8f891](https://github.com/hyophyop/qmtl/commit/a0d8f891e755eacbed07f012f0d33964f7743eca) | [Successive allocations and contribution reconciliation](design_results.md) |
| M53 | [#2278](https://github.com/hyophyop/qmtl/pull/2278) | [ce91bc48](https://github.com/hyophyop/qmtl/commit/ce91bc48bc690e9d19e04e454d0abba3c6b72618) | [Trade and depth recovery and route replacement](design_results.md) |
| M54 | [#2279](https://github.com/hyophyop/qmtl/pull/2279) | [0ab8e8c0](https://github.com/hyophyop/qmtl/commit/0ab8e8c06b05dadd3e6ecff15d1261a00d392c91) | [Composed strategies with bars across markets](design_results.md) |
| M55 | [#2281](https://github.com/hyophyop/qmtl/pull/2281) | [117b2de2](https://github.com/hyophyop/qmtl/commit/117b2de281a61653c9efa236ac0f62acf7d6f8c2) | [World reevaluation and approval scope](design_results.md) |
| M56 | [#2282](https://github.com/hyophyop/qmtl/pull/2282) | [ddb6584f](https://github.com/hyophyop/qmtl/commit/ddb6584f29f087f4494b6a37ba26a1de41a5fb14) | [World lifecycle and installed recovery checks](design_results.md) |

The M5 merge is the [second parent of `7aea7287`](https://github.com/hyophyop/qmtl/commit/7aea728700210da682e801857a7e20946fd219c5). In a checkout with full history, `git merge-base --is-ancestor 276cfb1a origin/next` returns zero if it is included. The `--first-parent` view can omit this PR.

For M7 distinguish the revision measured in the [product review](product.md) from the [milestone PR](https://github.com/hyophyop/qmtl/milestone/12). In the resume command’s `--json` output, find M7 in `stages`. Check `merge` and `unresolved` under `pulls`, then `unchecked` under `issues`. Before integration `merge` is `null`. [#2131](https://github.com/hyophyop/qmtl/issues/2131) links the gaps found and evidence from reruns.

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

## M4 · From publication to consumer acknowledgement

M1–M3 reached `next` through [#2132](https://github.com/hyophyop/qmtl/pull/2132), [#2133](https://github.com/hyophyop/qmtl/pull/2133) and [#2134](https://github.com/hyophyop/qmtl/pull/2134). M4 checked services at 26fe648c and installation tests at b3b5324e against 51e7429b. Follow the [setup and ownership boundaries](services.md) before running these commands. The [timestamps and comparisons](https://github.com/hyophyop/qmtl/blob/next/verification/m4-services.json) cover one pass on 2026-12-26 with macOS 26.5.2 arm64, Python 3.11.18, JDK 26, QuestDB 9.4.3 and rustc 1.100.1 in debug mode. Other builds overlapped part of the measurements.

```sh
set -e
bash scripts/check_install.sh > installed.log 2>&1
uv run --locked python -m scripts.check_guest > guest.log 2>&1
uv run --locked python -m scripts.service_record installed.log guest.log > service-record.json
```

| SDK | Placement | Startup ms | Reopen and compare ms | Post-application crash to ack 20 ms | Allocated / logical MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| Python | `pseudo-distributed` | 5149.79 | 4918.34 | 368.84 | 29.90 / 360.75 |
| Python | `distributed` | 6125.16 | 4467.82 | 354.28 | 28.90 / 360.78 |
| Rust | `pseudo-distributed` | 5752.68 | 5019.46 | 376.08 | 24.77 / 360.78 |
| Rust | `distributed` | 5912.74 | 5244.83 | 330.87 | 24.06 / 360.75 |
| Python | `pseudo-distributed` + volume | 4923.35 | 5223.49 | 358.09 | 75.64 / 410.95 |
| Rust | `pseudo-distributed` + volume | 5429.20 | 5340.96 | 358.33 | 71.54 / 410.91 |

Startup includes opening the owner and client through the readiness reply. Reopening includes comparing both receipts, analysis and per-row evidence. Disk usage sums allocated blocks and file lengths just after the two submissions. Shared installation files are excluded. The dedicated volume contains a copy of the executable. For Python and Rust, provisioning took 73 and 84ms. Backup through verification of the same inputs and application at the new location and shutdown took 6.84 and 5.76s. A single run cannot establish a performance advantage.

- All four pairs passed real submissions and restart, duplicates, conflict and gap, generation fencing, world denials and recovery, lost replies and pinned subscription restoration. Each produced 20 quotes, 18 means and zero real orders. Killing DAG Manager at 13 applications and zero acknowledgements preserved the original application times and reached ack 20. The same faults ran with dedicated volumes.
- Reconstruct timestamps by adding each stage in `relative` to `origin_ns` in nanoseconds. `event_ms` is the original sample time. Natural continuous cuts were 5 for Python and 6 for Rust. All delayed writes handed off at 6 and a later reader saw history through 20. Functional comparisons map only environment addresses and generated IDs. D1 has no action deadline.
- The Linux 7.0.14-linuxkit aarch64 guest contacted services on the Mac via TLS. After discarding the first client container, reconnecting, comparing the receipt, input and effects and exiting took 721ms for Python and 441ms for Rust. Five processes remained. Wrong CA, project, credential, mode, feature and address did not start local services.
- A copy of real M3 schema 1 data retained the run and ack 20 through migration to 2. All five additional timestamp series stayed empty. The prior binary could not start. Separate tests rejected a pre-revocation backup, tampered copy, interrupted handoff and old credentials, restoring the original policy and inputs at the new location.
- These research services share one physical host. External orders, host loss, high availability and live authorization remain outside this trial. [M5](../roadmap.md) starts with the independent strategy and load cases at ff998b54.

## M5 · Recording execution and dispatch recovery

[Milestone 10](https://github.com/hyophyop/qmtl/milestone/10) merged at `276cfb1a` in [PR #2136](https://github.com/hyophyop/qmtl/pull/2136). All dispatch trials used recording sinks.

- At `41b7f7ec` installed Python and Rust packages independently declared A, B, B1, M and the registered expression. `scripts/paper_checks.py` reuses each IR in local and isolated processes in both modes. Neither SDK requires a language rewrite. Interrupt acceptance, commit, propagation, first record and reconciliation separately. A changed strategy receives no contingent fill without the corresponding order.
- The [process trial](https://github.com/hyophyop/qmtl/blob/next/verification/m5-process.json) at `2df38c2a` varied one prerequisite during preparation. Only the control consumed once. All 11 blocked cases consumed zero. Cumulative times in ns since waiting began cover application of changes, preparation and commitment or refusal. SIGKILL followed 0, 169 and 339 of 339 bytes on a local socket. The three times run from the interruption request through exit, restoration and retry checks. Each left zero inventory, 10 uncertain reserved lots and zero resends. Recheck uses synthetic time, storage and socket operations use the real paths.
- [Sender loss](https://github.com/hyophyop/qmtl/blob/next/verification/m5-host.json) at `de74ca28` separated a macOS arm64 record owner from a Linux aarch64 sender. After independent consumption and TLS recording, remove the sender container and temporary filesystem before reply. Cumulative times mark commitment, receipt, removal, journal restoration and replacement verification. This single trial took about 734ms through verification. Recover the digest, order and reservation, transfer to epoch 2, and reject the old sender with zero resends. Sender-local recovery alone blocked transmission. Separate physical failures, regions and high availability remain unverified.
- The [channel report](https://github.com/hyophyop/qmtl/blob/next/verification/market_channels.json) at `2851d7e2` checks 114,612,189 rows across eight files. Clipping final quote freshness at UTC midnight reduced the July `quotes` discrepancy from 19,739μs to zero. Keep file order for collector ties in the [observation study](replay.md). Inter-venue application order and fills are unknown.

### Reproducing recordings

```sh
bash scripts/check_install.sh
export PYTHONPATH="$PWD/python"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m scripts.strategy_cases > recording.json
uv run --locked python -m pytest -q -W error tests/runtime/test_{dispatch,paper,strategy,decisions}.py
uv run --locked python -m scripts.dispatch_trial --kernel "$QMTL_KERNEL"
uv run --locked python -m scripts.check_guest
uv run --locked python -m scripts.market_observations /tmp/qmtl-observed --fetch
```

### Attribution and latency

Read [executor measurements](latency.md) alongside the [criteria](replay.md). Commit `da18a672` checked 340 request vectors, 17,160 cumulative transitions and 837,590 partitions. LiquidHaskell validated the posting function for attributed and unallocated quantity. A mutant omitting the debit failed. At `54578bba` a lost reply and 2 late fills followed B's revocation. Separate, conditional reduction and full cancellation retained attribution (5, 3) and reservations (3, 1) until confirmation. Reposting A after full cancellation lost priority with a gap from synthetic time 5 to 8. External effect was unmeasured.

### Subscription changes and production rights

[Independent expectations](https://github.com/hyophyop/qmtl/blob/3534511d/contracts/fixtures/subscription.json) preceded implementation. In `tests/runtime/test_subscriptions.py` the DAG Manager in both modes recorded a complete snapshot with permissions, application positions, interval boundaries, results and producer generation in the same transaction. X@3 and Y@2 produced sums [6,14], retaining X at position 2. X@3 and Z@1 started the next interval at 3 and 1, producing [12,22] after Z's second value. The single following query reported ambiguity. Revoking X stopped the pinned query. The service process was killed and restarted immediately after replacement and again after revocation. Retrying an old request could not restore access. Removing record 7 blocked recovery.

Two simultaneous submissions of the first position applied once each to A and B. B remained after A left. Losing the final reader released the on-demand writer at committed position 2. Explicit collection retained its writer. Generation changes, gaps and conflicts required comparison of history and position. Publications from an old generation failed. Cache eviction used published history alone for restoration. Incremental and total costs were (5,105) for subscription and (13,113) for independent computation with both source and executable permissions.

The operator recording covers one scope with up to eight registered publications, six queries and 64 events. The public SDK first run uses the [D1 fixed subscription](../contracts/first_run.md). Dynamic public SDK membership submission and external catalog update latency are untested.

### Upgrade and custody change

In the [upgrade record](https://github.com/hyophyop/qmtl/blob/next/verification/m5-upgrade.json) from M4 `31d0532a` to M5 `9d4ca4c9`, submit twice, migrate WorldService and the events service to schema 3, then interrupt. DAG Manager and Gateway remained at 2. The trial reached interruption in 9.348 seconds and took 10.853 seconds for restart and reconciliation. WorldService refused rollback at both partial and complete migration. A service started with a different kernel failed the build check. After forward recovery the second receipt and all 20 inputs matched, application and acknowledgement reached 20 and the producer generation moved from 1 to 3. Stop services before migration. Rolling upgrades are unsupported.

A custody transfer initially let the replacement owner call `resume` after the first recorded order and increase the row count from 1 to 23. Following the [transfer expectations](https://github.com/hyophyop/qmtl/blob/70785942/contracts/fixtures/recording_service.json), `3c80478f` and `14245d38` bound both admission and the world decision to their original owner. Lookup, resume and resubmission at five stops retained original receipts and obligations. A new owner cannot append under the previous grant. Withdraw, reconcile and submit a fresh request. A restart under unchanged custody checks the original evidence.

Use full Git history, the [test environment](services.md) and the variables above.

```sh
uv run --locked python -m scripts.upgrade_trial
uv run --locked python -m pytest -q -W error tests/runtime/test_{snapshots,paper,policy}.py
```

### Coverage by mode

[Policy checks](services.md) at `4304e9a8` compared 25 D3, four D4 and six D5 cases per mode. Findings distinguish self-approval, accounts outside scope, expiration, applied revocation and an unproven bound. Regular clients, internal service credentials and operators with diagnostics disabled could not invoke these checks. Even a successful finding grants no trading authority.

At `4136b623`, M restores standing order P7 on Y. X and Y retain independent working quantities and fill histories under a common account limit. Y is never reissued. The same fill number on two distinct orders applies once per order. Mismatched market retries and insertion of standing state after the initial cut are refused. Installation tests in both languages exercise local and isolated runs, including M and registered operation recovery after executor interruption.

## M6 · Strategy review and world ledger

The [approval and revocation exercise](campaign.md) for [milestone 11](https://github.com/hyophyop/qmtl/milestone/11) gives author and operator commands and decisions on six hypotheses. Separate the fixed inputs and independent expectations for [accounting, allocation and contribution](https://github.com/hyophyop/qmtl/tree/c323e102/contracts/fixtures) from the [three-run comparison](https://github.com/hyophyop/qmtl/blob/c323e102/contracts/fixtures/campaign.json).

- The [installed archive](https://github.com/hyophyop/qmtl/tree/next/verification/m6-campaign) covers eight trials on one installation at `9b6a62c2` across Python and Rust, local and external, normal and delayed. Use `uv run --locked python -m scripts.campaign_trial verify verification/m6-campaign` to check per-run strategy, input, decisions, ledgers and first differences in `raw.json.gz`. Do not carry timings to a new build.
- `tests/runtime/test_campaign.py` distinguishes stops between approval and activation, between application and reconciliation and the first record, and after O8. It covers late F8, unresponsive workers, restart on retained storage, transfer to a different owner, broken records and double use of the 12-lot limit. Operators issue approval and stop requests. `resume` advances executor application.
- `tests/runtime/test_world_book.py` and `tests/runtime/test_portfolio_service.py` preserve unknown obligations after duplicate receipt and correction of synthetic statements. These tests fix input histories, policy, evaluation, limits, executors and account state. Live promotion, high availability and real venue reconciliation are unsupported.
- The [post-review trials](https://github.com/hyophyop/qmtl/tree/next/verification/m6-review) use the [independent boundary cases](https://github.com/hyophyop/qmtl/commit/5872da94) and the installation at `4e7a4bbb`. Both target runs stop despite a damaged approval record in another account. With −10 cents available after fees, even a matching statement remains unconfirmed. A reversal of the final two-lot fill preserves the earlier lot, its 1,005-cent payable and two open lots. Rechecked five previously failing regressions and eight installed combinations.
- The `f4281f3e` rehearsal uses that executable to migrate from M4 and M5, stopping after two of four journals change. Compare receipt history and acknowledgements after resumption and refusal of old writers. The in-flight M5 command retains its reservation with no reissue after withdrawal. With full Git history and the [verification environment](services.md), run `uv run --locked python -m scripts.upgrade_trial --from-stage M5`. Replace the last argument with `M4` for M4. Run `uv run --locked python -m pytest -q tests/scripts/test_campaign_evidence.py` to check the archived results and executable identities against the installation.

## M7 · From installation to reconciliation

The [product review and rerun](product.md) connects the installation at [2a6bd65b](https://github.com/hyophyop/qmtl/commit/2a6bd65b) to retained evidence. [#2131](https://github.com/hyophyop/qmtl/issues/2131) covers research samples and recording strategies. Use the GitHub query above to distinguish the implementation history from the integration commits.

- [#2139](https://github.com/hyophyop/qmtl/issues/2139) links [regressions for six prior review comments](https://github.com/hyophyop/qmtl/commit/d27a7b58). They cover a consumer freezing after shared computation, unseen old quotes and expiry, repeated cancellation and implicit session cleanup, and interrupted copies on dedicated storage.
- [#2137](https://github.com/hyophyop/qmtl/issues/2137) exposes [three research submissions](forecast.md) in both SDKs. At [c227f6e5](https://github.com/hyophyop/qmtl/commit/c227f6e5) the service prevents a missing confirmed result from becoming a fresh run.
- The [counterexample](https://github.com/hyophyop/qmtl/issues/2140#issuecomment-8092328707) in [#2140](https://github.com/hyophyop/qmtl/issues/2140) allowed another request ID to rewrite the same revision. Following the [contract and expectations](https://github.com/hyophyop/qmtl/commit/d082438e), compare source checks with committed runs. Hold reuse of a damaged sequence and resume with the same ID once the original evidence is restored.
- In [#2141](https://github.com/hyophyop/qmtl/issues/2141), [separate submissions](https://github.com/hyophyop/qmtl/issues/2141#issuecomment-8092870807) committed quote 11 at the wrong time. Under the [contract and expected results](https://github.com/hyophyop/qmtl/commit/a0337c6a), check both neighbouring commitments before recording any new data. In [two projects from an earlier installation](https://github.com/hyophyop/qmtl/issues/2141#issuecomment-8093193718) the service isolated inconsistent revisions and preserved the other results and receipts.
- For [#2142](https://github.com/hyophyop/qmtl/issues/2142) we fixed the [comparison order and independent expectations](https://github.com/hyophyop/qmtl/commit/b4a75ea4) and checked the [continuation changes](https://github.com/hyophyop/qmtl/commit/bec0bfb1). The [product review](product.md) retains latency, transferred bytes and drain times for both builds with the same synchronization in `cost/`.
- The [first counterexample](https://github.com/hyophyop/qmtl/issues/2143#issuecomment-8094523044) for [#2143](https://github.com/hyophyop/qmtl/issues/2143) lost part of a record without reporting a write error. We added [per-owner checks](https://github.com/hyophyop/qmtl/commit/b2cfeedc) against the [contract and expected results](https://github.com/hyophyop/qmtl/commit/c264d13c). See `load/confirmed.json` and `matrix` in `raw.json.gz` for the initial failure, resume, repeat and restart in order.
- The [first counterexample](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8094881459) for [#2144](https://github.com/hyophyop/qmtl/issues/2144) showed publication without acceptance evidence and a completed analysis with reversed ports. We applied the [contract and expectations](https://github.com/hyophyop/qmtl/commit/87eace8e) to the [receipt journal and execution boundary](https://github.com/hyophyop/qmtl/commit/ed49e53d). Inspect `receipts` in each product review `matrix` row and `upgrade/V5.json` for studies migrated from schema 5.
- [#2145](https://github.com/hyophyop/qmtl/issues/2145) separates [late replies from early exits](https://github.com/hyophyop/qmtl/issues/2145#issuecomment-8095529817). [Both SDKs and the supervisor](https://github.com/hyophyop/qmtl/commit/31697ff2) check the time of the complete reply against the [contract and expectations](https://github.com/hyophyop/qmtl/commit/35c5063b). The installation test now waits for [initial readiness before reading](https://github.com/hyophyop/qmtl/issues/2144#issuecomment-8095872694). See `startup` for existing and fresh projects in the product review's `matrix` and compare receipts after reopening.
- [#2146](https://github.com/hyophyop/qmtl/issues/2146) started with [a missing revocation defaulting to allowed revision 1](https://github.com/hyophyop/qmtl/issues/2146#issuecomment-8096259577). Compare the [expectations](https://github.com/hyophyop/qmtl/commit/bce30f09) and [recheck](https://github.com/hyophyop/qmtl/issues/2146#issuecomment-8096513138). The [journal 7 read checks](https://github.com/hyophyop/qmtl/commit/fa11dd88) and [rejection of a different runtime build](https://github.com/hyophyop/qmtl/issues/2131#issuecomment-8096513182) run separately.
- The [response](https://github.com/hyophyop/qmtl/issues/2147#issuecomment-8096958938) and [request](https://github.com/hyophyop/qmtl/issues/2147#issuecomment-8097038244) in [#2147](https://github.com/hyophyop/qmtl/issues/2147) contained valid JSON but fell short of their announced lengths. The [transport boundary](https://github.com/hyophyop/qmtl/commit/2a14093d) applies the independent [response](https://github.com/hyophyop/qmtl/commit/bebe4c8c) and [request](https://github.com/hyophyop/qmtl/commit/beb58360) expectations. Find the [installed checks](https://github.com/hyophyop/qmtl/issues/2147#issuecomment-8097379269) for attempts and original runs in `matrix` under `responses`, and connection counts and HTTP bytes in `cost/`.
- In the [first counterexample](https://github.com/hyophyop/qmtl/issues/2148#issuecomment-8097642959) for [#2148](https://github.com/hyophyop/qmtl/issues/2148), the next call received the previous decision after an interrupted read. The [kernel connection](https://github.com/hyophyop/qmtl/commit/3cfa8439) now enforces the [deadline and recovery expectations](https://github.com/hyophyop/qmtl/commit/22f8e484). The [recheck](https://github.com/hyophyop/qmtl/issues/2148#issuecomment-8097855429) found three committed entries before and after interruption, then four after both resume and repeat. It produced one recording command. The [connection comparison](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8097821490) used the two previous builds. See `cost/` in the [product review](product.md) for this build's bytes and delays.
- In the [first counterexample](https://github.com/hyophyop/qmtl/issues/2149#issuecomment-8098015232) for [#2149](https://github.com/hyophyop/qmtl/issues/2149), saving quote 11 lost quote 6 but still reported completion. With [expectations per owner](https://github.com/hyophyop/qmtl/commit/c7a7895b) and [the fix](https://github.com/hyophyop/qmtl/commit/0c3f982a), an append that changes an earlier observation, parent result or confirmation rolls back. The receipt and committed results survive for resumption with the same ID.
- [Two transfer experiments](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8098437957) ruled out buffering. [Removing the server version header](https://github.com/hyophyop/qmtl/commit/3e14758d) preserves request logging, content type, length and date. [Additional comparisons](https://github.com/hyophyop/qmtl/commit/c4da3415) retain the first observations and pool only fresh intervals on both builds.
- [#2150](https://github.com/hyophyop/qmtl/issues/2150) reproduced [lost evidence](https://github.com/hyophyop/qmtl/issues/2150#issuecomment-8099061220) and [a locally consistent replacement](https://github.com/hyophyop/qmtl/issues/2150#issuecomment-8099524643). The [lineage check](https://github.com/hyophyop/qmtl/commit/0e8caeb6) and [order of decisions](https://github.com/hyophyop/qmtl/commit/2a6bd65b) hold new requests and existing reads until prior records agree. See [recovery with the same IDs](forecast.md).
- [Separate read trials](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8099593270) reduced the body of [confirmed successes](https://github.com/hyophyop/qmtl/commit/4dd12adf) and reused [one connection](https://github.com/hyophyop/qmtl/commit/4651ce11). The [product review](product.md) covers [HTTP traffic in both directions](https://github.com/hyophyop/qmtl/commit/e037e119) and [32 additional pairs](https://github.com/hyophyop/qmtl/issues/2142#issuecomment-8099675371).

## M8 · Valuation and recovery

[Upgrade and comparative trials](consistency.md) preserve independent expectations and both performance captures. Check the M8 merge and outstanding items in the query above before continuing the [M9](../roadmap.md#m9) dispatch study.

## M9 · Dispatch latency and improvements

[Historical observations and paired trials](dispatch.md) link the first deadline crossing to the scope of each commit and to recovery tests. [M10](../roadmap.md#m10) separates gains in market data receipt from processing cost.

## M10 · Public market data and decision recovery

[Reception and replay](receiver.md) preserve the first valid copy and its expiry across path counts. Both installed SDKs exercised research registration, lookup, stop and history after stop. [Raw evidence and summaries](https://github.com/hyophyop/qmtl/tree/95b02ca39e9a8484b9ddf871d65e46c0b9f35432/verification/m10-receiver) separate denominators, omissions and deadlines by run before and after recovery changes. Recording commands are synthetic. A zero-miss 5ms deadline and live dispatch remain unsupported. Full local verification passed 840 Python tests, Haskell and Rust tests, documentation and installation checks. [M11](../roadmap.md#m11) separates journal commit costs from receiver waits.

## M11 · Path generations and dispatch latency

[#2167](https://github.com/hyophyop/qmtl/issues/2167)–[#2169](https://github.com/hyophyop/qmtl/issues/2169) commit connection charges and generations together, recover each reader’s selection and original expiry and bind the route to one command and reservation. [Checks and records](network_measurements.md) separate three archived M10 runs, 30 instrumented trials, 10 configurations × five loads × three repeats and 30 interrupted processes. Each comparison retained all 2,805 required observations and 117 commands exactly once. All 117 commands exceeded 5 ms. Default routes and durability are unchanged. No exchange orders were sent.

## M12 · Mock sending and unresolved reserves

[Send records](send_paths.md) cover 1,764 local trials at 3 and 10 levels and three points of abrupt termination. Of 34,398 attempts, 33,894 completed through the response body, 252 arrived before body stalls and 252 did not arrive and retained reserves. No setting met 5ms for first new and 8ms for total refresh. Warming and dynamic selection stay off. Local verification passed 1,001 Python checks, installation and recovery of both SDKs, and Haskell contracts and proofs. Effects on live accounts and external networks remain untested.

## M13 · Channels and path selection

[Channel and path verification](path_experiments.md) found the first signal and mock command differences at the second synthetic observation on both venues. Of 21 six-path subsets requiring path 8, only the minimum-cost prefix missed an event in the following interval. Slots are released only on confirmed termination. An aborted candidate generation cannot be reused. The 1,183 Python tests including two review regressions, Haskell, Rust and installed checks passed. Concurrent venue capture, six Tokyo connections and host or OS measurements were omitted as requested. Measurements for 15 physical loads and 20 techniques are empty. No automatic selection or trading authority was enabled.

## M14 · Quote sessions and acceptance order

- Replayed all 25 [quote session and acceptance cases](dispatch_ordering.md) as full, single, batched and restarted runs. Nineteen differed before the fix. Disconnects preserve the highest position and original expiry. Late acceptance and duplicates after a fill cannot renew the wait or dispatch again.
- Local checks passed 1,239 Python tests, Haskell and Rust checks, installation, recovery and docs. Across 32 pairs of four repeated reads of an unchanged journal, kernel IPC fell from 380,800 to 0 bytes. Startup, initial replay and storage costs remain. No order deadline is established.

## M15 · Recording-world submission and recovery

[Both installed SDKs](world_submission.md) distinguish an empty intention at quote 41 on `day1@7` from an unavailable input on `gap@7`. Four accepted requests with lost responses were recovered across languages and ID modes without resubmission. After fixing the missing recording reference in the remote package, 1,267 Python tests and the Haskell, Rust, documentation and installation checks passed. Across 512 paired planning runs kernel round trips halved. No p99 improvement was established.

## M16 · Composition and private state recovery

[#2182](https://github.com/hyophyop/qmtl/issues/2182) and [#2183](https://github.com/hyophyop/qmtl/issues/2183) verified exchange of declarations and state transitions in Python and Rust. Resumption after quote 41 retains buy decisions at 42 and 45. [Environment, load and comparison](composition.md) cover the recording kernel. The full local suite and both GitHub checks passed. [M17](../roadmap.md#m17) covers registered functions and [M18](../roadmap.md#m18) covers world review.

## M17 · Registered operations and event handlers

In [#2184](https://github.com/hyophyop/qmtl/issues/2184), each installed SDK checked the semantics, builds and examples registered by the other. Four declarations including negative floor division and consecutive confirmation produced identical bytes and simulated commands. The five handler calls on `day1@7` chose bids only at 42 and 45. Resuming in the other SDK after storing the first call or its result did not commit it twice. [Verification](operations.md) covers two parameterized forms in recording runs. Arbitrary code deployment and live timing qualification remain outside the evidence.

## M18 · World capabilities and two-market review

For [#2185](https://github.com/hyophyop/qmtl/issues/2185), both installed SDKs agreed on review capabilities, preparation, shared limits, amendments, fills and reconciliation. Ten rows produced two new orders, one amendment and one fill. One lot remained open, so confirmed attribution was withheld. A separate seven-row recording reconciled at 90. The other language recovered after separate DAG Manager and world interruptions.

A delayed optional read exposed a fault injection even when the read was skipped. The reproducer and fix passed all 1,402 Python tests, Haskell, Rust, docs and installation checks. [Two runs including instrumentation and logging](market_review.md) agreed on 8,000 inputs and 3,840 required sends without losses or duplicates. In bursts 33/560 and 91/560 commands missed 5 ms. Neither real-time qualification nor live order authority was granted.

## M19 · Editing bars, pairs and signals

[#2190](https://github.com/hyophyop/qmtl/issues/2190) and [#2191](https://github.com/hyophyop/qmtl/issues/2191) checked A and M expansion and observed signal edits. Raising A’s threshold first changed row 2. Changing its target fallback first changed row 4. Moving M’s price from 4 to 5 left the peer’s order intact. Replacing maximum with minimum in the signal expression moved the first order from row 5 to row 3.

[Installed package checks and costs](event_rules.md) covered four condition changes, six cross-language recoveries and refusal of 28 invalid files with the originals intact. Retries added no commands. Local CI passed 1,445 Python tests, Haskell and Rust checks, documentation and both installed SDKs. Execution requests shrank by 63 bytes for A and 266 for M. A’s p99 rose over 1,024 pairs and fell over 2,048 pairs. Live deadlines remain unqualified.

## M20 · Quote and fill decisions and state recovery at expiry

[#2194](https://github.com/hyophyop/qmtl/issues/2194) added `is_fill()` and `reset_on_expiry` to both SDKs. The fill decision sees inventory after a fresh fill. Clearing only the confirmation derived from the expired quote moves the next bid request from row 10 to row 9. Four installed recoveries in both directions included duplicate notifications, a superseded timer and a fill during cancellation. All preserved the state across 13 rows and four mock commands. Both clients rejected 16 invalid edits before acceptance.

In the [reproduction](reactions.md), cumulative time for 8,192 edits fell from 4,040 to 3,023ms in Python and 499 to 412ms in Rust. Rust p99 rose in the first trial. After removing extra copies a separate comparison measured 71.5→67.5µs. The earlier 96 quotes and new 13 rows yielded matching responses across their respective comparisons. Local CI (including 1,472 Python tests) and the GitHub branch and pull request checks passed. External measurements were skipped.

## M21 · Strategy composition with named inputs and parameters

For [#2195](https://github.com/hyophyop/qmtl/issues/2195), [both installations](named_inputs.md) produced the same 540-byte declaration and receipt for eight operations across binding orders and languages. Reversing the subtraction roles or changing the window changed the first decision. Eight attempts to reuse the original key with an edited declaration failed. After recovery both languages agreed on six rows of private state, bid intents at 42 and 45 and the simulated new and cancel requests.

Full local checks (1,504 Python tests, Haskell, Rust, docs and installations) and both branch and PR checks passed. For 8,192 local construction and export calls, each language retained 8,880,128 bytes. Cumulative times fell from 1,158 to 790ms for Python and 125 to 98ms for Rust. Both rounds improved p99, though the maximum grew for Python in the first and Rust in the second. Duplicate keys already collapsed into a dictionary cannot be detected.

## M22 · Sharing identical registered calculations within an event

The [registered call comparison](call_sharing.md) for [#2197](https://github.com/hyophyop/qmtl/issues/2197) shared equal operations and argument expressions within each event. Calls fell from ten to five with the same states and decisions across six rows, simulated new order in row 3 and cancel request in row 4. The installed SDKs recovered four stops before and after the first confirmed result and rejected 14 invalid declarations.

Local checks (1,522 Python tests, Haskell, Rust, documentation and both installations) and branch and PR checks passed. The first revision increased legacy p99 from 41.095 to 43.077ms. Removing request reconstruction from journal verification gave 43.128→37.477ms. Across 256 pairs of 96 synthetic quotes each, enabling sharing gave a p99 of 40.944→28.371ms. Requests grew by 56 bytes per run. Replies shrank by 7,240 bytes and stored frame bodies by 15,638 bytes with the local in-memory journal.

## M23 · Selecting finalized bars within an explicit age limit

[Issue #2199](https://github.com/hyophyop/qmtl/issues/2199) covered [closed bars and age limits](bar_age.md). Ages of 61,999 and 62,000ms passed, and 62,001ms held. A revision reduced width from 10 to 8 ticks. In 11 rows, quotes 42 and 47 produced buy intentions. Rows 2 and 7 recorded a simulated new order and a cancellation request. No fills occurred. Preparation for review originally missed an absent bar when combining both policies. Tests covered both sides of the backfill.

The local suite (1,560 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. Installed clients recovered four times and rejected 18 bad inputs and four conflicting requests. Local incremental replay with 512 bars and 96 quotes took 20.729→8.834ms at p99 in 512 pairs and 28.669→13.150ms in 1,024 pairs. Request and response sizes stayed the same. The maximum rose for short windows.

## M24 · Editing private state and outputs in a saved strategy

[Issue #2201](https://github.com/hyophyop/qmtl/issues/2201) covered [private state and output edits](state_edit.md) in both SDKs. Adding `armed` alone left decisions unchanged over 15 rows. The three-tick filter on `previous` changed the first decision at row 11. Gating the output on prior `armed` after both edits moved the first difference to row 2. The simulated new order and cancel request moved from rows 2 and 7 to rows 13 and 15. Neither a cancellation confirmation nor a fill occurred.

Both edit directions and four resumptions passed. The clients rejected six conflicting requests and eight invalid files. The local suite (1,589 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. In the last 8,192 edits, p99 went from 501.8 to 476.5µs in Python and 122.0 to 97.7µs in Rust. Aggregate I/O stayed the same. The Python maximum rose in all three runs.

## M25 · Required strategy features and their first use

[Issue #2202](https://github.com/hyophyop/qmtl/issues/2202) checked [features and first use](feature_sites.md) in both SDKs. `explain` located the required features of nine declarations. Replacing two state updates with constants and disabling call sharing on `mixed` reduced the history from two bars to zero and moved the first registered operation to the output.

The four installed paths rejected 32 attempts after the handshake. They submitted no unsupported declaration and created no reference. Both examples initially added empty consumer details to review refusals, failing the installed check. They preserve review replies and show the preflight stage even when a campaign feature has no strategy location. The local suite (1,618 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. In the last 8,192 iterations p99 went from 452.3 to 408.6µs in Python and from 86.5 to 57.6µs in Rust. I/O stayed the same. Each language showed one p99 increase in intermediate runs.

## M26 · First differences between two runs of one recording

[Issue #2204](https://github.com/hyophyop/qmtl/issues/2204) checked [first differences](trace_comparison.md) 48 times over four installed paths. Editing only the state update first changed state on row 10 and decisions on row 11, with no command change over 15 rows. The event timelines with 100ms and 102ms expiry diverged at row 7. Reads and restart did not advance a run stopped after its first decision. An explicit resume completed all 15 rows.

The local suite (1,640 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. Across 96 rows two full SDK reads transferred 136,588B and one comparison transferred 1,262B. Final p99 over 512 pairs on 96 rows went from 27.608 to 13.625ms. In one round the 15-row comparison p99 increased between builds.

The first client-only wheel lacked the comparison validators. Both modules now ship in it. An isolated import test explains the first strategy from just the wheel without loading server recording code.

## M27 · Optional inputs with a reason for missing data

In [#2206](https://github.com/hyophyop/qmtl/issues/2206) the [optional input](optional_input.md) recorded why eligibility was missing on row 3, when the previous bar exceeded the age limit by 1ms. When the handler must wait for eligibility, the strategy requested cancellation of O8 on row 7. When the handler could reset confirmation on absence, the request came on row 3. There was no cancel acknowledgement or fill. Four restarts across the two installed SDKs each recorded seven calls exactly once.

The local suite (1,666 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. Checks of applied calls no longer serialize the original request again. Over two rounds of 1,536 pairs the optional p99 went from 4.617 to 4.228ms and 4.375 to 4.054ms. The required maximum increased in both. External measurements were omitted.

## M28 · First decisions and holds on inputs and commands

In [#2208](https://github.com/hyophyop/qmtl/issues/2208) the [first decision and holds](first_result.md) identified a target of 8 on the closed bar in row 2. The missing quote held the command. An unfinished bar and a duplicate did not count as decisions, but a correction did. Across 52 reads by the installed SDKs, the two rows survived a restart. Explicit resumption produced 13 rows and four simulated commands.

The local suite (1,675 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. Across 2,048 pairs, p50 for generating the 96-row summary went from 35.500 to 28.333µs. The extra evidence added 295B to the response and p50 including reading and validation went from 1.431 to 1.494ms. External measurements were omitted.

## M29 · Recovering a receipt after an uncertain request

In [#2209](https://github.com/hyophyop/qmtl/issues/2209), [request recovery](request_recovery.md) kept the client that checked `day1@7` from taking over a `gap@7` run accepted with the same `q7` on another device. Four installed paths made 60 reads per server. The seven-step lost-reply case recovered the same receipt.

The local suite (1,680 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. Compared with fetching scope separately on an older server, each read saved one HTTP call and 394B. The check added 85B over the original lookup and p99 rose in five of six comparisons. External measurements were omitted.

The preparation branch for M30 through M39 is `codex/m30-m39-sdk`. Run `git fetch origin next codex/next-core codex/m30-m39-sdk` and `git log --reverse --oneline origin/next..origin/codex/m30-m39-sdk` to find pending changes by issue number. The last commit for each issue includes its verification record. Check the integration table and each PR merge commit on GitHub to identify integrated stages. A commit on the preparation branch alone does not establish that the full suite passed for that stage.

## M30 · Reading and resuming the accepted run

In [#2211](https://github.com/hyophyop/qmtl/issues/2211), [reads and resumption](accepted_run.md) now select the originally accepted run. Restoring a project and accepting the same ID and plan could no longer cause an old handle to create jobs, rows or commands on its replacement. Each of four installed paths delivered exactly one resumption when the reply was lost.

The local suite (1,713 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. Reading by run ID saved 62B or 66B per HTTP call. In two rounds p99 fell while p50 rose in three of four comparisons. External measurements were omitted.

The revision variable in the `git show` examples uses braces so that zsh cannot interpret `:scripts` as a substitution. The 12 commands in the two languages for M29 and M30 matched the Git files in Bash and zsh. Apply the [same correction from the preparation branch](https://github.com/hyophyop/qmtl/commit/e0bb5dbd4f375c4f31858b245684caae379a4afc) to the respective guides when integrating M31, M32, M34, M35 and M37.

## M31 · Reopening the original run across sessions

The [run reference](run_reference.md) in [#2212](https://github.com/hyophyop/qmtl/issues/2212) reopened the same run across sessions and SDKs. One read uses current authority and checks the receipt. Four installed paths verified seven cases and thirteen malformed strings. Reads created no new jobs, rows, commands or withdrawals.

The local suite (1,715 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. Each reference took 105B. Compared with lookup by request ID, total p99 rose on six rows and fell on 96 rows in both rounds. External measurements were omitted.

## M32 · Checking authoring and recovery with installed clients

[#2213](https://github.com/hyophyop/qmtl/issues/2213) verified [cross-language authoring and recovery in installed clients](portable_authoring.md). The installed package tests now exercise the M26 fix that lets Python compare runs without importing a service module. The SDKs rejected 26 invalid cases in total. Successful runs in the common world recorded four receipts, four jobs, 24 rows and two simulated commands. Reads started no new runs.

The local suite (1,715 Python tests, Haskell, Rust, docs and installed clients) and branch and PR checks passed. Median offline verification time for twelve inputs fell from about one second to 84ms in both rounds. External measurements were omitted.

## M33 · Strategy state in ticks and lots

In [#2215](https://github.com/hyophyop/qmtl/issues/2215), [price and quantity state](amount_state.md) kept the prior four ticks and two lots when row 2 quoted five ticks. Eight comparisons in both directions located the first change to one state update at row 1. Four recoveries preserved 13 rows and four simulated commands. Invalid units and versions in intermediate rows were rejected.

Full local checks (1,753 Python tests, Haskell, Rust, docs and installed packages) and the branch and PR checks passed. Reusing validated rows and commands lowered the 96-row median in both rounds. The 13-row p95 increased. Transfer sizes stayed unchanged. Live orders and external measurements were omitted.

## M34 · Deadlines for waiting on an accepted run

In [#2217](https://github.com/hyophyop/qmtl/issues/2217), [waiting for a run](wait_deadline.md) stopped starting a read at the deadline. A result checked at 19 ms qualified under a 20 ms limit and one at 20 ms timed out. After a 750 ms wait, all four clients read a different run and then the original one. Cancelling either asynchronous wait triggered no resumption or withdrawal.

The local suite (1,784 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. Reusing a worker kept transfer sizes unchanged and lowered p99 for 96 rows in both rounds. The second round had higher p99 for six rows. External measurements and live orders were omitted.

## M35 · Consistent stages and completion of accepted runs

For [#2218](https://github.com/hyophyop/qmtl/issues/2218), [run progress checks](run_progress.md) in both SDKs rejected responses claiming both initial acceptance and reconciliation. Reapproval retained the reconciled command and one reserved lot. Restarting the DAG and world separately reproduced three recorded commands and one simulated fill over ten inputs each time.

The local suite (1,914 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. A further review caught an empty command list and zero count hiding O8 in a reported journal. A recording failure now preserves its recovery guidance when the decision is active. A concurrent stop takes priority. Each installed path performed 100 progress reads plus 32 reapproval reads. Transfer sizes for matched cases stayed constant and validation p99 fell, while round-trip p99 rose for 96 rows and review. External measurements and live orders were omitted.

## M36 · Reusing closed-bar targets and two-market changes

For [#2220](https://github.com/hyophyop/qmtl/issues/2220), [reusing outputs](event_outputs.md) let authors extend a closed-bar target and a two-market change expression from the other SDK. A target of three lots with one already held requested two lots and kept them reserved until cancellation was confirmed. Arrival order and the deadline moved the first command between rows three and four.

The local suite (1,934 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. The clients rejected 24 invalid edits before submission and resumed four runs across languages. Median edit times fell in all eight comparisons. All four target totals rose in the first measurement. When rebuilt from the published commits, three fell and one rose. External measurements and live orders were omitted.

## M37 · Rebinding market roles in both SDKs

For [#2221](https://github.com/hyophyop/qmtl/issues/2221), [rebinding market inputs](market_roles.md) preserved seven declarations on round trips in both directions. The first one-lot buy of Y was on row three when the markets and tape were swapped together, and on row two when only the roles changed. Python rejected label reads during authoring.

The local suite (1,964 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. Installed SDKs rejected 28 invalid edits and resumed eight interrupted runs across languages. Sizes were unchanged. All twelve median edit times and eight p99 values fell. External measurements and live orders were omitted. A separate build from the published commits reduced median and total editing time in all twelve comparisons. Both Rust target p99 values rose.

## M38 · Checking per-row commands in evaluation and simulation

For [#2222](https://github.com/hyophyop/qmtl/issues/2222), [per-row command checks](run_commands.md) in both SDKs rejected a four-tick order on row two listed at five ticks. Each installed path made 98 reads and reopened the same run after errors without a mutation request. Identical valid edits to both copies still require reconciliation with the original journal.

The local suite (1,972 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. We reran tests affected by the pause and repeated a comparison that had used identical binaries. HTTP sizes stayed constant. Python median validation time for a 13-row simulation rose by 4.124 and 4.333 µs. External measurements and live orders were omitted. After rebuilding from the published commits, the 13-row validation median rose by 4.333 and 4.250µs over baseline. The one-tick counterexample remained reproducible.

## M39 · Running the strategy authoring guide from the beginning

For [#2223](https://github.com/hyophyop/qmtl/issues/2223), both SDKs ran the [strategy authoring guide](authoring_guide.md) in fresh projects. The first evaluation identified one duplicate and five decisions in six rows. Each project had one receipt, one job and no hypothetical or recorded commands. Only `lab.watch` was registered separately. The 15 exported strategies matched byte for byte, totalling 8,314 B per SDK.

The local suite (1,980 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. Both examples emitted 778 B to stdout. With reused and rebuilt installations, total elapsed time fell for Python and rose for Rust. External measurements and live orders were omitted.

## M40 · Checking integration history when resuming work

For [#2232](https://github.com/hyophyop/qmtl/issues/2232), the [history check](roadmap_history.md) compares PRs and merge commits assigned to milestones with both sets of records and checks the local checkout and two GitHub branches separately. Using the tracker state after M37, it found the first discrepancy at M35 in a checkout with records through M34. An archive matched 37 records and left 111 Git checks unknown. A separate query identified 25 closed milestones among 28 stages missing from the M13 roadmap. Retained M7 evidence can be verified independently of current source comparison.

The local suite (2,002 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. The two implementations produced identical output for all 512 pairs. Median and total local query time fell in all four rounds, while p99 rose in one. With the milestone list added, median status processing time increased by 0.054 and 0.044 ms. GitHub response times and trading latency were outside this measurement.

## M41 · Checking names and semantics in registered operations

For [#2234](https://github.com/hyophyop/qmtl/issues/2234), [operation binding checks](operation_bindings.md) reproduced altered results from substituted constructors. Python rejected the substitutions before registration or submission and Rust rejected them at compile time. Registering the correct declarations under the same names and versions preserved three build identifiers and 17 results across the installed packages.

The local suite (2,020 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. The three Python registration bodies totalled 937 B. Across the two runs of two rounds each, median time from declaration through logging fell in Python and median compilation check time rose in Rust. Separate observations cover calculation costs and p99 variation between identical Rust executables. External measurements and live orders were omitted.

### Rechecking retained results

The [history comparison](roadmap_history.md) checks which changes are present. The 29 commands below read retained results and independent examples from M5 through M13 and M18. They cover eight SDK, mode and scenario combinations for the [M6 ledger](campaign.md), [M7 product results](product.md), [M8 account valuation](consistency.md), [path candidates](path_experiments.md) and [two-market review](market_review.md). The two M13 studies check implementations against example inputs. These commands use no external market feeds, Tokyo host measurements or live orders.

At the M41 merge commit from the table above, prepare the [development tools and dependencies](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) and run this from the repository root with Bash or zsh. On macOS arm64 and Python 3.11.18, the commands wrote 630,178 B to stdout. The SHA-256 of the concatenated output in this order was `47ea5252451b06d1c8109f6a3b540b443de5dda39d16405b65aadbb61dd00965`. An archive without Git history or a preconfigured installation or kernel reproduced it. On revisions that change commands or output formats, inspect each report's checks and the first difference.

```sh
(
  set -eu
  export PYTHONPATH="$PWD/python" UV_PYTHON=3.11 PYTHONHASHSEED=457
  output=$(mktemp)
  trap 'rm -f "$output"' EXIT
  append_qmtl_report() {
    uv run --locked python -m "scripts.$1" "${@:2}" >> "$output"
  }
  append_qmtl_report latency_report verification/m5-latency/market-placement
  append_qmtl_report latency_report verification/m5-latency/reverse
  append_qmtl_report latency_report verification/m5-latency/synthetic
  append_qmtl_report action_report verification/m5-actions/paired.json.gz
  append_qmtl_report action_report verification/m5-actions/raw.json.gz
  append_qmtl_report budget_trial verification/m5-budget
  append_qmtl_report campaign_trial verify verification/m6-campaign
  append_qmtl_report product_trial verify verification/m7-product
  append_qmtl_report verify_product --summary
  append_qmtl_report latency_report verification/m7-product/load/first
  append_qmtl_report action_report verification/m7-product/load/actions.json.gz
  append_qmtl_report action_report verification/m7-product/load/paired.json.gz
  append_qmtl_report budget_trial verification/m7-product/load/capacity
  append_qmtl_report consistency_cost verification/m8-consistency/cost
  append_qmtl_report consistency_cost verification/m8-consistency/first
  append_qmtl_report ready_trial verification/m9-dispatch
  append_qmtl_report ready_history
  append_qmtl_report product_trial verify verification/m10-receiver/installation
  append_qmtl_report market_report
  append_qmtl_report network_baseline
  append_qmtl_report network_report
  append_qmtl_report network_adoption
  append_qmtl_report network_recovery
  append_qmtl_report network_encoding
  append_qmtl_report send_report --full
  append_qmtl_report channel_study
  append_qmtl_report path_study
  append_qmtl_report latency_report verification/m18-review
  append_qmtl_report latency_report verification/m18-review/concurrent
  wc -c < "$output"
  shasum -a 256 < "$output"
)
```

## M42 · Roadmap query costs and recovery of unresolved reviews

For [#2238](https://github.com/hyophyop/qmtl/issues/2238), [roadmap reads and recovery](roadmap_reviews.md) use one status read and request details only for unresolved reviews. The original PR and count survive missing details or a subsequent resolution. We marked 16 actual reviews as pending locally and verified all 16 comment links again after an interrupted connection. A failed status read produces no report.

The local suite (2,046 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. With 42 stages and no outstanding reviews, GitHub cost fell from 891 to 51 points and the response shrank by 1,122 B. Median and total local processing time fell in two rounds of 1,024 comparisons using fixed responses. The p99 rose in preliminary trials and fell in the final comparison.

## M43 · Checking every recorded row and its private state

For [#2239](https://github.com/hyophyop/qmtl/issues/2239), [run result checks](run_rows.md) rejected a negative size after the first decision with the command journal unchanged, even on row 95 without a command. Each installed reader rejected 120 contradictory observations in 150 lookups and recovered all six original runs. Partial prefixes, older summaries and different quote and order markets remained valid. [#2241](https://github.com/hyophyop/qmtl/issues/2241) covers the separate first difference report for two runs.

The local suite (2,064 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. Median Python validation for 96 rows rose from 0.0683 ms to 0.4235 ms in the first implementation. Removing copies of decision fields brought it to 0.2960–0.3033 ms. All 12,430 field decisions and transfer sizes matched after simplification. Validation p99 rose over the earlier reader. Round-trip changes were mixed.

## M44 · Checking private state versions and initial values in recorded comparisons

For [#2241](https://github.com/hyophyop/qmtl/issues/2241), [first state difference checks](comparison_state.md) traced two distinct seeds that agreed on the first decision and diverged on row 10 at version 4. The service refused seven formerly accepted histories. Each of four installed readers opened 12 runs, refused 32 contradictory reports including 20 previously accepted, and read the original results again. Neither SDK changed the runs during comparison. A summary cannot establish actual writes on omitted rows.

The local suite (2,078 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. All 9,355 history and response outcomes matched after removing redundant checks. Median combined Python time for 96 rows fell by 18.9–19.3% from the earlier version. Checking a reply with no difference added about 1.4–1.5 µs to the client median. Body sizes stayed fixed. Some maxima rose and Rust round trips had mixed results.

## M45 · Checking the first attempt and observed interval in run summaries

In the [two-market example](summary_observations.md) for [#2243](https://github.com/hyophyop/qmtl/issues/2243), sequence 41 on row 1 is the first attempt while waiting for Y. Sequence 501 on row 2 triggers the first bid for X. The last event occurred at 9ms, arrived at 11ms and applied at 12ms. The summary reports the receipt interval of 0–11ms. A trailing automatic expiry leaves that interval unchanged.

The local suite (2,100 Python tests, Haskell, Rust, docs and installed packages) and both branch and PR checks passed. Each of four installed readers refused 132 contradictory replies and read the ten original runs again. We also checked output from the original M15 and M27 summary functions. All 16,748 Python boundary outcomes agreed after simplification. For 96 rows the median fell in the Python response and Rust summary checks. Transfer sizes stayed fixed. Some maxima rose and the short review cost more to check. We skipped venue measurements and live account orders.

## M46 · Checking campaign summaries against the account ledger

The [two-market review](recording_summary.md) for [#2246](https://github.com/hyophyop/qmtl/issues/2246) separates one simulated fill from zero recorded fills before approval. A completed run with a reservation outstanding has a confirmed net of `null`. Reopening after cancellation in the other slot showed 90 and 0 in their respective slots. A separate run marked one tick lower showed −100.

The local suite (2,109 Python tests, Haskell, Rust, documentation and installed packages) and the GitHub branch and PR checks passed. Each installed reader refused 127 inconsistent replies and read the 14 original runs again. A separate test followed one receipt through both service restarts and withdrawal. Each reader preserved 44 valid observations and refused 15 contradictions. We also checked results from the M15 and M27 summary functions. Both sets of Python boundary outcomes agreed before and after simplification. Removing repeated comparisons reduced median Python validation time against the first implementation of the same checks. Validation cost more than before we added the checks. Transfer sizes stayed fixed and round-trip p99 varied by round. We skipped venue measurements and live account orders.

We cloned only the implementation branch from GitHub and repeated the [M6 exercise](campaign.md) with the packages built at `efacdd7d`. Comparing the [eight trials](https://github.com/hyophyop/qmtl/tree/next/verification/m46-recording-summary/campaign) with M6 at `9b6a62c2` matched all 404 decision rows, orders and states across 24 runs. Net assets were 100,780 cents in the normal case and 100,790 cents with delay and withdrawal. The delayed run first diverged at decision 22.

The ledger’s `audit_count` changed from 46 to 7 in the normal case and from 23 to 4 with delay and withdrawal. Reservations, fills and settlements still accounted for six and three entries respectively. Under the [M8 valuation rule](consistency.md), the ledger uses one mark at the latest source position Q60 (950 ms) in place of 40 or 20 individual marks. Use this command to check the summary against the new raw records.

```sh
uv run --locked python -m scripts.campaign_trial verify verification/m46-recording-summary/campaign
```

## M47 · Causality of forecast inputs and decisions

[#2248](https://github.com/hyophyop/qmtl/issues/2248) · [#2249](https://github.com/hyophyop/qmtl/issues/2249) · [Verified behavior and reproduction steps](design_results.md#m47)

The full local suite (2,129 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52583914073) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52583956674) checks passed. External measurements and live orders were excluded.

## M48 · Signed targets and per-slot order plans

[#2250](https://github.com/hyophyop/qmtl/issues/2250) · [#2251](https://github.com/hyophyop/qmtl/issues/2251) · [Verified behavior and reproduction steps](design_results.md#m48)

The full local suite (2,156 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52597559849) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52597566327) checks passed. External measurements and live orders were excluded.

## M49 · Dynamic discovery and multi-source handoff

[#2252](https://github.com/hyophyop/qmtl/issues/2252) · [#2253](https://github.com/hyophyop/qmtl/issues/2253) · [#2254](https://github.com/hyophyop/qmtl/issues/2254) · [Verified behavior and reproduction steps](design_results.md#m49)

The full local suite (2,175 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52620248181) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52620255643) checks passed. External measurements and live orders were excluded. In the first local run on the earlier `d1a321b2`, the 1 MiB request test with the final byte just inside the deadline returned `kernel_unavailable`. The cause was not established. With the same commit and deadline, all 18 kernel exchange tests, 12 extra repetitions of that case and the full rerun passed.

## M50 · Sharing and placement changes by consumer

[#2255](https://github.com/hyophyop/qmtl/issues/2255) · [#2256](https://github.com/hyophyop/qmtl/issues/2256) · [Verified behavior and reproduction steps](design_results.md#m50)

The full local suite (2,210 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52912880702) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52912886428) checks passed. External measurements and live orders were excluded.

## M51 · Account reservations and execution boundaries

[#2257](https://github.com/hyophyop/qmtl/issues/2257) · [#2258](https://github.com/hyophyop/qmtl/issues/2258) · [Verified behavior and reproduction steps](design_results.md#m51)

The full local suite (2,225 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52917532648) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52917543402) checks passed. External measurements and live orders were excluded.

## M52 · Successive allocations and contribution reconciliation

[#2259](https://github.com/hyophyop/qmtl/issues/2259) · [#2260](https://github.com/hyophyop/qmtl/issues/2260) · [#2273](https://github.com/hyophyop/qmtl/issues/2273) · [#2277](https://github.com/hyophyop/qmtl/issues/2277) · [Verified behavior and reproduction steps](design_results.md#m52)

The full local suite (2,327 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52925262141) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52925266951) checks passed. External measurements and live orders were excluded.

## M53 · Trade and depth recovery and route replacement

[#2261](https://github.com/hyophyop/qmtl/issues/2261) · [#2262](https://github.com/hyophyop/qmtl/issues/2262) · [Verified behavior and reproduction steps](design_results.md#m53)

The full local suite (2,373 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52930170128) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52930189365) checks passed. External measurements and live orders were excluded.

## M54 · Composed strategies with bars across markets

[#2263](https://github.com/hyophyop/qmtl/issues/2263) · [#2264](https://github.com/hyophyop/qmtl/issues/2264) · [Verified behavior and reproduction steps](design_results.md#m54)

The full local suite (2,401 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52944451239) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52944458319) checks passed. External measurements and live orders were excluded.

## M55 · World reevaluation and approval scope

[#2265](https://github.com/hyophyop/qmtl/issues/2265) · [#2266](https://github.com/hyophyop/qmtl/issues/2266) · [Verified behavior and reproduction steps](design_results.md#m55)

The full local suite (2,429 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52950067657) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52950080707) checks passed. External measurements and live orders were excluded.

## M56 · World lifecycle and installed recovery checks

[#2267](https://github.com/hyophyop/qmtl/issues/2267) · [#2268](https://github.com/hyophyop/qmtl/issues/2268) · [#2280](https://github.com/hyophyop/qmtl/issues/2280) · [Verified behavior and reproduction steps](design_results.md#m56)

The full local suite (2,453 Python tests, Haskell, Rust, documentation and installed packages) and [branch](https://github.com/hyophyop/qmtl/actions/runs/52956785803) and [PR](https://github.com/hyophyop/qmtl/actions/runs/52956859418) checks passed. External measurements and live orders were excluded.

The [42 design comparisons since M46](design_audit.md) are complete. Both languages cover exactly the rules marked partial at M46. The same source exported without Git history produced byte-identical `--design-only --audit --json` output with `git` and `gh` unavailable. Each synchronous and asynchronous reader in both installed SDKs checked 188 restart replies and 302 account replies.
