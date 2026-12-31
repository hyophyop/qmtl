# Implementation roadmap

Write a strategy once, reproduce its decisions in research and execution, and explain capital use and performance across strategies. The first user milestone is **M3, two DAG submissions and recovery**. Extend the same submissions to distributed services and simulated orders, then repeat the journey from installation to the world ledger in M7.

Work on [runtime environments #2106](https://github.com/hyophyop/qmtl/issues/2106) and [domain design #2121](https://github.com/hyophyop/qmtl/issues/2121) together. Preserve D1–D5 in the [decision record](design/README.md) and evaluate the six hypotheses through comparisons. Check [implementation coverage](architecture/implementation_traceability.md) for evidence of support.

See the [verification record](verification/progress.md) for resume commands and results by stage.

## How to proceed

[GitHub milestones](https://github.com/hyophyop/qmtl/milestones) indicate **when to verify all acceptance criteria for an issue**. Follow each stage title to see its assigned issues. The text links to work that starts earlier. For example, implement input selection for [#2124](https://github.com/hyophyop/qmtl/issues/2124) in M1 and finish the issue in M5 when shared results and the send boundary can be tested.

1. When resuming, compare changes on both branches, active PRs, outstanding criteria and the coverage table. Choose the smallest observable behavior that unlocks the next step. If a decision or external resource is pending, continue independent work.
2. Compare success, refusal and recovery with [independent expectations](https://github.com/hyophyop/qmtl/tree/next/contracts). Connect builds and implementation tests to CI. Record the first divergence and untested conditions. Measure latency and backlog as soon as a path can be exercised.
3. Record verified criteria, commit or PR, reproduction steps and the next unfinished behavior in the issue. Link code and tests to the Concept ID in the coverage table. Expand the relevant issue or link a follow-up for gaps found during integration.
4. Follow the [branch workflow](https://github.com/hyophyop/qmtl/blob/next/AGENTS.md). Settle design changes on `next` and verify implementations on `codex/next-core`. Check stage outcomes and evidence for assigned issues before integrating through a PR targeting `next`. Carry outstanding criteria into later stages and continue.

The [design audit](verification/design_audit.md) separates implementation gaps and verification work for M47–M56.

## M1

**[Core and time contracts](https://github.com/hyophyop/qmtl/milestone/6)** · [#2122](https://github.com/hyophyop/qmtl/issues/2122) · [#2125](https://github.com/hyophyop/qmtl/issues/2125)

Start with a Haskell package and tests for [#2124](https://github.com/hyophyop/qmtl/issues/2124) and [#2125](https://github.com/hyophyop/qmtl/issues/2125). Using GHC 9.14.1, apply 20 quotes within one second exactly once in order and compare with a one-second interval control. Then test [D3 bar selection and input freezing](architecture/time.md) with `bar_selection.json` and `frozen_quote.json`.

Accept valid inputs and detect late bars and mixed Q41/Q42 observations. Compare the defects caught and costs of types, property tests and [LiquidHaskell verification](verification/assurance.md) on the same function. Trace the decision from source to test in [#2122](https://github.com/hyophyop/qmtl/issues/2122).

## M2

**[Strategy definition and common runtime](https://github.com/hyophyop/qmtl/milestone/7)** · [#2107](https://github.com/hyophyop/qmtl/issues/2107) · [#2109](https://github.com/hyophyop/qmtl/issues/2109)

Connect M1 time rules to [versioned built-ins](architecture/sdk.md) in [#2126](https://github.com/hyophyop/qmtl/issues/2126) and named ports and fixed TagQuery in [#2123](https://github.com/hyophyop/qmtl/issues/2123). Start data submissions for [#2108](https://github.com/hyophyop/qmtl/issues/2108) and the common comparison suite for [#2110](https://github.com/hyophyop/qmtl/issues/2110).

Read the same DAG in both modes and check real service startup, readiness and shutdown. After a lost response, retrying the same request recovers the original run and a conflicting payload is rejected. Distinguish storage lag from missing capabilities and explain unsupported actions.

## M3

**[First run and recovery with two DAGs](https://github.com/hyophyop/qmtl/milestone/8)** · [#2111](https://github.com/hyophyop/qmtl/issues/2111) · [#2112](https://github.com/hyophyop/qmtl/issues/2112) · [#2113](https://github.com/hyophyop/qmtl/issues/2113) · [#2114](https://github.com/hyophyop/qmtl/issues/2114) · [#2120](https://github.com/hyophyop/qmtl/issues/2120)

Use M2 services and the contiguous read position from [#2115](https://github.com/hyophyop/qmtl/issues/2115). From a clean installation, submit [two DAGs](contracts/first_run.md) with each of the Python and Rust SDKs in a real `pseudo-distributed` environment. Prepare QuestDB storage and the fixed subscription automatically.

Remove two overlaps between history and subscription to obtain 20 spreads and 18 averages. Recover the same run and subscription after storage delays, lost responses and restarts. Check first results and error diagnosis for [#2129](https://github.com/hyophyop/qmtl/issues/2129) and block orders and promotion in research runs.

## M4

**[Storage, recovery and distributed operation](https://github.com/hyophyop/qmtl/milestone/9)** · [#2110](https://github.com/hyophyop/qmtl/issues/2110) · [#2115](https://github.com/hyophyop/qmtl/issues/2115) · [#2116](https://github.com/hyophyop/qmtl/issues/2116) · [#2118](https://github.com/hyophyop/qmtl/issues/2118)

Run the M3 sample across the four combinations of [two modes](architecture/architecture.md) and two SDKs. Compare actual storage, delivery and application positions and restart outcomes. Prevent local fallback after a remote connection failure and preserve external resources on shutdown.

Start interruption, ownership generation changes and migration tests for [#2117](https://github.com/hyophyop/qmtl/issues/2117) and [#2119](https://github.com/hyophyop/qmtl/issues/2119) on the data path. Report single-host and multi-host coverage separately. Test interrupted sends and handover of uncertain orders with the executor in M5.

## M5

**[Strategy execution and latency validation](https://github.com/hyophyop/qmtl/milestone/10)** · [#2106](https://github.com/hyophyop/qmtl/issues/2106) · [#2108](https://github.com/hyophyop/qmtl/issues/2108) · [#2117](https://github.com/hyophyop/qmtl/issues/2117) · [#2119](https://github.com/hyophyop/qmtl/issues/2119) · [#2123](https://github.com/hyophyop/qmtl/issues/2123) · [#2124](https://github.com/hyophyop/qmtl/issues/2124) · [#2126](https://github.com/hyophyop/qmtl/issues/2126) · [#2127](https://github.com/hyophyop/qmtl/issues/2127) · [#2128](https://github.com/hyophyop/qmtl/issues/2128)

Combine M1–M4 to test completed-bar, stateful quote and multi-market strategies and a registered user operation. Use the B1 submission from each SDK for [replay and recording-only sends](verification/replay.md) without rewriting it. Verify results, isolation and deadlines before comparing the total cost of [local incremental and shared computation](architecture/placement.md).

Check [authority and reservations](architecture/execution.md) just before sending. Reconcile after process interruption and host loss without duplicate sends. Assess missing and duplicate required events, backlog and recovery, and per-action deadlines separately. The 50ms interval describes the input. Measurements without a specified deadline are exploratory. Summarize support evidence by environment in [#2106](https://github.com/hyophyop/qmtl/issues/2106).

## M6

**[Strategy lifecycle and portfolio operations](https://github.com/hyophyop/qmtl/milestone/11)** · [#2121](https://github.com/hyophyop/qmtl/issues/2121) · [#2129](https://github.com/hyophyop/qmtl/issues/2129) · [#2130](https://github.com/hyophyop/qmtl/issues/2130)

Connect M5 support evidence to [evaluation, simulation, approval and suspension](contracts/core_loop.md). Let authors and operators inspect approval scope, executor application, remaining obligations after revocation and conditions for resuming.

Reconcile allocations, reservations, partial fills, costs and unallocated balances in the [world ledger](architecture/portfolio.md). Distinguish confirmed attribution from the estimated effect of excluding a strategy in replay. Record the reasons to adopt, defer or reject each hypothesis in [#2121](https://github.com/hyophyop/qmtl/issues/2121).

## M7

**[Product completeness review](https://github.com/hyophyop/qmtl/milestone/12)** · [#2139](https://github.com/hyophyop/qmtl/issues/2139) · [#2137](https://github.com/hyophyop/qmtl/issues/2137) · [#2140](https://github.com/hyophyop/qmtl/issues/2140) · [#2141](https://github.com/hyophyop/qmtl/issues/2141) · [#2142](https://github.com/hyophyop/qmtl/issues/2142) · [#2143](https://github.com/hyophyop/qmtl/issues/2143) · [#2144](https://github.com/hyophyop/qmtl/issues/2144) · [#2145](https://github.com/hyophyop/qmtl/issues/2145) · [#2146](https://github.com/hyophyop/qmtl/issues/2146) · [#2147](https://github.com/hyophyop/qmtl/issues/2147) · [#2148](https://github.com/hyophyop/qmtl/issues/2148) · [#2149](https://github.com/hyophyop/qmtl/issues/2149) · [#2150](https://github.com/hyophyop/qmtl/issues/2150) · [#2131](https://github.com/hyophyop/qmtl/issues/2131)

Reproduce and fix [session and storage lifetime](architecture/architecture.md), [shared computation timing](architecture/time.md) and [quote sequence and expiry](architecture/sdk.md) cases from earlier reviews.

Connect [training, decisions and grading](contracts/forecast.md) in the implementation map. Check scores, directions, intents and proposals without producing external commands. Check that another request ID cannot change a frozen revision or shift observation times between separately submitted windows.

[#2142](https://github.com/hyophyop/qmtl/issues/2142) compares response time per event, bytes transferred and time to the last completion with identical inputs and durability. Check interruption, recovery and reasons for withholding first. [#2143](https://github.com/hyophyop/qmtl/issues/2143) checks completion and resumption when only part of a write takes effect. [#2144](https://github.com/hyophyop/qmtl/issues/2144) checks the [accepted plan](contracts/core_loop.md) against the definition to execute. [#2145](https://github.com/hyophyop/qmtl/issues/2145) checks [startup](architecture/architecture.md) failures and readiness time before reopening the same path. [#2146](https://github.com/hyophyop/qmtl/issues/2146) checks changes to [read access](contracts/core_loop.md), recovery and expiration of earlier approvals. [#2147](https://github.com/hyophyop/qmtl/issues/2147) checks partial requests, recovery from partial responses and connection reuse. [#2148](https://github.com/hyophyop/qmtl/issues/2148) checks that an interrupted write or reply from the kernel cannot supply a late result to a different decision. [#2149](https://github.com/hyophyop/qmtl/issues/2149) checks that [saving the next result](contracts/forecast.md) preserves earlier observations and confirmations.

[#2150](https://github.com/hyophyop/qmtl/issues/2150) checks recovery of existing reads and new forecasts and grades with the same ID after loss of [evidence for earlier results](contracts/forecast.md).

Recheck M1–M6 on the same build in [#2131](https://github.com/hyophyop/qmtl/issues/2131). New users should be able to follow installation through the first result and recovery. Operators should be able to trace the same strategy from inputs to decisions, authority and performance reconciliation.

Link missing behavior between the epics to issues. Fix and retest defects on required paths. Publish verified coverage, limitations and revalidation conditions in both languages. Run tests without live orders. Live approval remains separate.

## M8

**[Account valuation and consistent recovery](https://github.com/hyophyop/qmtl/milestone/13)** · [#2153](https://github.com/hyophyop/qmtl/issues/2153) · [#2154](https://github.com/hyophyop/qmtl/issues/2154) · [#2155](https://github.com/hyophyop/qmtl/issues/2155) · [#2156](https://github.com/hyophyop/qmtl/issues/2156) · [#2163](https://github.com/hyophyop/qmtl/issues/2163)

Distinguish the last arrival, actual application and price used to value the account in the [recording exercise](contracts/core_loop.md). Reverse the resume order and compare valuation and attribution after withdrawal and a late fill. Prevent false completion and expanded grants when overlapping stop records, approval receipts or [first analysis](contracts/first_run.md) results are missing. Recover the same request. Interrupt and resume [journal migration](verification/services.md) and check for new grants and duplicate orders.

See [evidence and reproduction](verification/consistency.md) for approval records across upgrades and measured costs in both modes.

## M9

**[Dispatch latency investigation and improvements](https://github.com/hyophyop/qmtl/milestone/14)** · [#2152](https://github.com/hyophyop/qmtl/issues/2152) · [#2157](https://github.com/hyophyop/qmtl/issues/2157)

Locate the first deadline miss for [required actions](verification/latency.md) in queueing, decisions, authorization, durable recording and dispatch. Vary one condition at a time in repeated runs at equal load. Apply changes that preserve authority, reservations, commitment before dispatch and reconciliation after interruption. Compare latency including logs, bytes, backlog and recovery. Sample SDK reads separately.

[Investigation results](verification/dispatch.md) identify missed deadlines and where the improvement applies.

## M10

**[Market data over multiple WebSockets and latency evaluation](https://github.com/hyophyop/qmtl/milestone/15)** · [#2158](https://github.com/hyophyop/qmtl/issues/2158) · [#2159](https://github.com/hyophyop/qmtl/issues/2159) · [#2160](https://github.com/hyophyop/qmtl/issues/2160) · [#2161](https://github.com/hyophyop/qmtl/issues/2161) · [#2162](https://github.com/hyophyop/qmtl/issues/2162) · [#2174](https://github.com/hyophyop/qmtl/issues/2174)

Declare [multiple WebSocket connections](contracts/market_data.md) with equivalent settings in Python and Rust. Start with the public Binance Spot best bid and offer. Check first valid copies and channel order. Replay decisions after connection replacement and restart. Compare each consumer’s observations before and after sharding and sharing.

Use M10 reception and processing costs as the baseline for later path trials. Distinguish reception on a fresh install from earlier verification records.

## M11

**[Separate logical subscriptions and commands from physical paths and reduce overhead](https://github.com/hyophyop/qmtl/milestone/16)** · [#2167](https://github.com/hyophyop/qmtl/issues/2167) · [#2168](https://github.com/hyophyop/qmtl/issues/2168) · [#2169](https://github.com/hyophyop/qmtl/issues/2169)

Separate [subscription and command](architecture/network.md) history from physical connections. Locate the first missed deadline and reduce delays while preserving durability. Compare [technique costs](verification/network_cost.md) with features off, observing and applied. Verify rollback.

## M12

**[Order dispatch paths and reconciliation after failure](https://github.com/hyophyop/qmtl/milestone/17)** · [#2170](https://github.com/hyophyop/qmtl/issues/2170) · [#2171](https://github.com/hyophyop/qmtl/issues/2171)

Test [pre-send recovery](architecture/execution.md) against a mock venue. Compare first orders, urgent cancellations, full refreshes and late fills across pool isolation, warmup and path selection.

## M13

**[Verify paths per venue and environment](https://github.com/hyophyop/qmtl/milestone/18)** · [#2172](https://github.com/hyophyop/qmtl/issues/2172) · [#2173](https://github.com/hyophyop/qmtl/issues/2173)

Implement comparisons of [channel observations](contracts/market_data.md) and [cost and limit](verification/network_cost.md) checks by subscription count, address and host. This milestone covers implementation and functional tests against independent inputs. It excludes simultaneous venue capture and field measurements with changed connection counts, hosts or OS settings, including six paths in Tokyo. Fixed recording subsets and synthetic outcomes cannot establish performance in deployment.

## M14

**[Consistent dispatch and reconciliation after resync and late notices](https://github.com/hyophyop/qmtl/milestone/19)** · [#2178](https://github.com/hyophyop/qmtl/issues/2178) · [#2179](https://github.com/hyophyop/qmtl/issues/2179)

At the [recording dispatch boundary](architecture/execution.md), check quote sessions and original expiry across disconnects and restarts. Reverse acceptance and fill notifications and interrupt a partially applied fill. Reconcile leaves, usage, amendments, cancellations and any repeat dispatch.

## M15

**[World submission and request recovery in both SDKs](https://github.com/hyophyop/qmtl/milestone/20)** · [#2180](https://github.com/hyophyop/qmtl/issues/2180) · [#2181](https://github.com/hyophyop/qmtl/issues/2181)

Start [world submission](contracts/strategy_authoring.md) with existing strategies. Check data revision, default action, placement and the first decision or hold in both languages and modes. Recover the run in the other language after a lost reply using the reference fixed before transmission. Distinguish reads, resume and withdrawal.

## M16

**[Composable strategies and private state replay](https://github.com/hyophyop/qmtl/milestone/21)** · [#2182](https://github.com/hyophyop/qmtl/issues/2182) · [#2183](https://github.com/hyophyop/qmtl/issues/2183)

Validate template and handwritten [common declarations](architecture/sdk.md) at the same boundary. Find the first differences across 60 and 30 bars, chosen branches, previous and next state, quotes, fills and expiry. Commit each decision and state update once across SDKs and restarts.

## M17

**[Registered operations and event handlers](https://github.com/hyophyop/qmtl/milestone/22)** · [#2184](https://github.com/hyophyop/qmtl/issues/2184)

Distinguish [registered operations](contracts/strategy_authoring.md) and their allowed builds in both SDKs. Check negative floor division, handler state and output, and missing inputs. Apply only the first reply matching the pending call, deadline, state and managed scope, including after interruption.

## M18

**[Capability-based world review and integrated SDK verification](https://github.com/hyophyop/qmtl/milestone/23)** · [#2185](https://github.com/hyophyop/qmtl/issues/2185)

Connect a multi-market strategy to [world review](contracts/core_loop.md) and identify the first use of a missing capability. Compare evaluation, recording simulation, review, recovery and [workload checks](verification/replay.md) end to end in both installed SDKs. No live authority is granted.

## M19

**[Template expansion and lossless editing of existing strategies](https://github.com/hyophyop/qmtl/milestone/24)** · [#2190](https://github.com/hyophyop/qmtl/issues/2190) · [#2191](https://github.com/hyophyop/qmtl/issues/2191)

Expand [target and two-market partial quote templates](architecture/sdk.md) in both SDKs and compare with directly authored rules. Preserve the inputs, order and operation versions of [existing expressions that read a signal](contracts/strategy_authoring.md). After editing in the other language, check recovery of the original, the first difference for a change, refusal locations and cost.

## M20

**[Quote and fill decisions and state recovery at expiry](https://github.com/hyophyop/qmtl/milestone/25)** · [#2194](https://github.com/hyophyop/qmtl/issues/2194)

Author [quote and fill decisions](architecture/sdk.md) in both SDKs and select state to reset at expiry. Check [outstanding quantities and private state](contracts/strategy_authoring.md) across duplicate fills, superseded timers and simultaneous inputs in either order. Resume from the other installed SDK and compare decisions and commands.

## M21

**[Strategy composition with named inputs and parameters](https://github.com/hyophyop/qmtl/milestone/26)** · [#2195](https://github.com/hyophyop/qmtl/issues/2195)

Use [named inputs](architecture/sdk.md) and edit parameters in both SDKs. Compare spread, finalized bar range and inventory limits in the [authoring example](contracts/strategy_authoring.md) with direct composition. Distinguish binding order from operand roles and check retries, refusal sites and cost.

## M22

**[Sharing identical registered calculations within an event](https://github.com/hyophyop/qmtl/milestone/27)** · [#2197](https://github.com/hyophyop/qmtl/issues/2197)

Let authors choose [within-event call sharing](architecture/sdk.md). Compare the registered calculations needed for state updates and decisions on one frozen input. Distinguish equal numbers from identical expressions and skip unselected branches. Check calls, orders, storage and processing costs across [retries and recovery](contracts/strategy_authoring.md) in both languages.

## M23

**[Selecting finalized bars within an explicit age limit](https://github.com/hyophyop/qmtl/milestone/28)** · [#2199](https://github.com/hyophyop/qmtl/issues/2199)

Compare the [required close and an explicit age limit](architecture/time.md) in both SDKs. Check the [contiguous window](architecture/sdk.md) across gaps, revisions and either side of the inclusive limit. Recover the same state and simulated commands in both directions.

## M24

**[Editing private state and outputs in a saved strategy](https://github.com/hyophyop/qmtl/milestone/29)** · [#2201](https://github.com/hyophyop/qmtl/issues/2201)

Read and edit the previous value, update expression and full buy output in [a declaration from the other language](contracts/strategy_authoring.md). Under the [composition rules](architecture/sdk.md), distinguish adding a state from replacing it. Verify the resulting inputs, earlier runs and expiry behavior.

## M25

**[Required strategy features and their first use](https://github.com/hyophyop/qmtl/milestone/30)** · [#2202](https://github.com/hyophyop/qmtl/issues/2202)

Inspect the first consumer of each feature in an [authored strategy](contracts/strategy_authoring.md) in both SDKs. Compare [feature checks](architecture/sdk.md) during offline inspection and before acceptance. Verify the first refusal and absence of side effects on an unsupported world.

## M26

**[First differences between two runs of one recording](https://github.com/hyophyop/qmtl/milestone/31)** · [#2204](https://github.com/hyophyop/qmtl/issues/2204)

After [running strategies](contracts/strategy_authoring.md) on one recording, locate the first changes in decisions, private state and commands. Compare only what current access permits. Distinguish partial progress, misaligned events and changed input. Label hypothetical and simulated commands separately.

## M27

**[Optional inputs with reasons for absence](https://github.com/hyophyop/qmtl/milestone/32)** · [#2206](https://github.com/hyophyop/qmtl/issues/2206)

Compare calls, private state and decisions for required and optional [handler inputs](contracts/strategy_authoring.md). Verify the reason and missing position sent to the [registered operation](architecture/sdk.md), resumption across placements and simulated commands.

## M28

**[First results separating strategy inputs from command holds](https://github.com/hyophyop/qmtl/milestone/33)** · [#2208](https://github.com/hyophyop/qmtl/issues/2208)

Check the first valid decision, missing input and command hold separately in the [run summary](contracts/strategy_authoring.md) and its trace. Preserve [world progress](contracts/core_loop.md) and distinguish pending cancellation from a need for more data.

## M29

**[Recover receipts against the original request](https://github.com/hyophyop/qmtl/milestone/34)** · [#2209](https://github.com/hyophyop/qmtl/issues/2209)

Both SDKs check a receipt against the [original submission](contracts/strategy_authoring.md) during recovery. Honor current [world permissions](contracts/core_loop.md) first and distinguish absent receipts, damaged references and different runs under the same ID.

## M30

**[Read and resume only the accepted run](https://github.com/hyophyop/qmtl/milestone/35)** · [#2211](https://github.com/hyophyop/qmtl/issues/2211)

An [existing handle](contracts/strategy_authoring.md) reads and resumes only its receipted run. A new acceptance with the same request ID and plan after a restore cannot be advanced by the earlier handle.

## M31

**[Reopen the original run after closing the session](https://github.com/hyophyop/qmtl/milestone/36)** · [#2212](https://github.com/hyophyop/qmtl/issues/2212)

After closing a session, use a [run reference](contracts/strategy_authoring.md) to verify the original receipt and read the current state. Both SDKs exchange the reference and perform one read with current permission.

## M32

**[Verify authoring and recovery on installed clients](https://github.com/hyophyop/qmtl/milestone/37)** · [#2213](https://github.com/hyophyop/qmtl/issues/2213)

Check the [authoring scenarios](contracts/strategy_authoring.md) for the first run, cross-language exchange, refusal sites, resume and result comparison on clients installed without the runtime. Compare to [existing expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_authoring.json) and distinguish separate evidence for review and timing.

## M33

**[Unit-checked private strategy state](https://github.com/hyophyop/qmtl/milestone/38)** · [#2215](https://github.com/hyophyop/qmtl/issues/2215)

Store and exchange previous prices and quantities with [both SDKs](contracts/strategy_authoring.md). Preserve [private state units](architecture/sdk.md) across edits and recovery. Check writes and output on the same event, missing inputs, expiry resets and commands.

## M34

**[Deadlines for waiting on an accepted run](https://github.com/hyophyop/qmtl/milestone/39)** · [#2217](https://github.com/hyophyop/qmtl/issues/2217)

Count lookup and validation in [both SDK waits](contracts/strategy_authoring.md). Separate late completion, reaching a stage, sampling once and expiry. Check that a read after cancellation still selects the same run.

## M35

**[Consistent stages and completion of accepted runs](https://github.com/hyophyop/qmtl/milestone/40)** · [#2218](https://github.com/hyophyop/qmtl/issues/2218)

Check [run status in both SDKs](contracts/strategy_authoring.md). Reject replies that mix acceptance with reconciliation. Preserve holds, recording authority under review, completed recording and reconciled stops separately. Read the original run again after rejection.

## M36

**[Reusing closed-bar targets and two-market changes](https://github.com/hyophyop/qmtl/milestone/41)** · [#2220](https://github.com/hyophyop/qmtl/issues/2220)

Reuse [closed-bar and two-market decisions](contracts/strategy_authoring.md) in the other language. Verify original outputs, input changes, market roles, receive deadlines, the first command and resumption after interruption.

## M37

**[Rebinding market roles in both SDKs](https://github.com/hyophyop/qmtl/milestone/42)** · [#2221](https://github.com/hyophyop/qmtl/issues/2221)

Rebind [strategy market inputs](contracts/strategy_authoring.md) in the other language and read them back. Verify joint renaming of roles and data, the first change when only roles are swapped on the same tape, the original run and resumption.

## M38

**[Checking per-row commands in evaluation and simulation](https://github.com/hyophyop/qmtl/milestone/43)** · [#2222](https://github.com/hyophyop/qmtl/issues/2222)

Check hypothetical and simulated commands against the original row order of their [run results](contracts/strategy_authoring.md). Both SDKs reject inconsistent contents or types and can read the same run again.

## M39

**[Running the strategy authoring guide from the beginning](https://github.com/hyophyop/qmtl/milestone/44)** · [#2223](https://github.com/hyophyop/qmtl/issues/2223)

Follow the [strategy authoring guide](contracts/strategy_authoring.md) from the first evaluation in a fresh project through input edits, state and registered operations. Compare both exports with independent expectations and detect drift between the examples and the guide.

## M40

**[Checking integration history when resuming work](https://github.com/hyophyop/qmtl/milestone/45)** · [#2232](https://github.com/hyophyop/qmtl/issues/2232)

Compare both languages' verification records with the merges reported by GitHub in the [resume command](verification/progress.md). Check whether the current checkout and each remote branch contain the merge commits. Distinguish missing records from unavailable history.

## M41

**[Checking names and semantics in registered operations](https://github.com/hyophyop/qmtl/milestone/46)** · [#2234](https://github.com/hyophyop/qmtl/issues/2234)

When declaring [registered operations](architecture/sdk.md), both SDKs reject names referring to different objects that would change the calculation. Preserve existing versions and checks for valid calculations, and allow another declaration under the same name.

## M42

**[Roadmap query costs and recovery of unresolved reviews](https://github.com/hyophyop/qmtl/milestone/47)** · [#2238](https://github.com/hyophyop/qmtl/issues/2238)

The [resume command](verification/progress.md) reads status once and looks up links only for unresolved reviews. Preserve each outstanding item and the original count even if its state changes or the connection fails during the follow-up. Verify query cost and recovery after failure.

## M43

**[Checking every recorded row and its private state](https://github.com/hyophyop/qmtl/milestone/48)** · [#2239](https://github.com/hyophyop/qmtl/issues/2239)

Check every event, decision and private state after the first decision in [run results](contracts/strategy_authoring.md). With both installed SDKs, reject invalid replies, read the same run using the original receipt and compare processing costs for partial and long recordings.

## M44

**[Checking private state versions and initial values in recorded comparisons](https://github.com/hyophyop/qmtl/milestone/49)** · [#2241](https://github.com/hyophyop/qmtl/issues/2241)

Check each side against its own state declaration when explaining the first difference in a [run comparison](contracts/strategy_authoring.md). Distinguish checks on the full observed history from contradictions detectable from the first reported row and its values alone.

## M45

**[Checking the first attempt and observed interval in run summaries](https://github.com/hyophyop/qmtl/milestone/50)** · [#2243](https://github.com/hyophyop/qmtl/issues/2243)

In [run summaries](contracts/strategy_authoring.md#summary-observations), distinguish requested and selected placement and the first attempt from the first valid decision. Check the receipt interval and preparation rows against the recording, then reopen the same run after a refusal.

## M46

**[Checking campaign summaries against the account ledger](https://github.com/hyophyop/qmtl/milestone/51)** · [#2246](https://github.com/hyophyop/qmtl/issues/2246)

In [campaign reviews](contracts/strategy_authoring.md#recording-summary), distinguish simulation from recorded effects and a cancellation request from its confirmation. Read the same run while another strategy holds a reservation and again after account reconciliation. The [two-slot example](verification/recording_summary.md) compares the account total with each run’s contribution.

## M47

**[Causality of forecast inputs and decisions](https://github.com/hyophyop/qmtl/milestone/52)** · [#2248](https://github.com/hyophyop/qmtl/issues/2248) · [#2249](https://github.com/hyophyop/qmtl/issues/2249)

Locate delayed inputs in forecast expressions and preserve cuts and lineage through fitting, inference and decisions.

## M48

**[Signed targets and per-slot order plans](https://github.com/hyophyop/qmtl/milestone/53)** · [#2250](https://github.com/hyophyop/qmtl/issues/2250) · [#2251](https://github.com/hyophyop/qmtl/issues/2251)

Compare quantities, weights, direct orders and quotes to a consistent snapshot before reservation.

## M49

**[Dynamic discovery and multi-source handoff](https://github.com/hyophyop/qmtl/milestone/54)** · [#2252](https://github.com/hyophyop/qmtl/issues/2252) · [#2253](https://github.com/hyophyop/qmtl/issues/2253) · [#2254](https://github.com/hyophyop/qmtl/issues/2254)

Reproduce membership changes and receipt and application order at the history boundary.

## M50

**[Sharing and placement changes by consumer](https://github.com/hyophyop/qmtl/milestone/55)** · [#2255](https://github.com/hyophyop/qmtl/issues/2255) · [#2256](https://github.com/hyophyop/qmtl/issues/2256)

Check rights, deadlines, continuity and switching cost before applying a prepared placement.

## M51

**[Account reservations and execution boundaries](https://github.com/hyophyop/qmtl/milestone/56)** · [#2257](https://github.com/hyophyop/qmtl/issues/2257) · [#2258](https://github.com/hyophyop/qmtl/issues/2258)

Include obligations once in cash, available inventory and risk limits and separate issuance from fills.

## M52

**[Successive allocations and contribution reconciliation](https://github.com/hyophyop/qmtl/milestone/57)** · [#2259](https://github.com/hyophyop/qmtl/issues/2259) · [#2260](https://github.com/hyophyop/qmtl/issues/2260) · [#2273](https://github.com/hyophyop/qmtl/issues/2273) · [#2277](https://github.com/hyophyop/qmtl/issues/2277)

Link proposal, approval and installation history to the account and verify postings and counterfactuals. Check the optional [maximum diversification policy](architecture/portfolio.md) against an independent solution and a separately sealed forward window.

## M53

**[Trade and depth recovery and route replacement](https://github.com/hyophyop/qmtl/milestone/58)** · [#2261](https://github.com/hyophyop/qmtl/issues/2261) · [#2262](https://github.com/hyophyop/qmtl/issues/2262)

Recover trades and depth from isolated inputs and handle duplicates and gaps during replacement.

## M54

**[Composed strategies with bars across markets](https://github.com/hyophyop/qmtl/milestone/59)** · [#2263](https://github.com/hyophyop/qmtl/issues/2263) · [#2264](https://github.com/hyophyop/qmtl/issues/2264)

Compose inputs, private state and outputs in both SDKs and resume the same definition.

## M55

**[World reevaluation and approval scope](https://github.com/hyophyop/qmtl/milestone/60)** · [#2265](https://github.com/hyophyop/qmtl/issues/2265) · [#2266](https://github.com/hyophyop/qmtl/issues/2266)

Reassess changed evidence and report approval scope, action limits and executor stops.

## M56

**[World lifecycle and installed recovery checks](https://github.com/hyophyop/qmtl/milestone/61)** · [#2267](https://github.com/hyophyop/qmtl/issues/2267) · [#2268](https://github.com/hyophyop/qmtl/issues/2268) · [#2280](https://github.com/hyophyop/qmtl/issues/2280)

Trace evaluation, nomination, simulation, approval and suspension and recover the complete path in both modes.

For the 42 M46 findings, check the archived initial classification separately from the current implementation table.

## Shared receive checks from M10 onward

Compare receipt of the same events over 1, 2, 4 and 8 paths separately from processing load. Publish gains and costs from receipt through decisions and recording dispatch, regressions and conditions that prevent adoption.

See [public reception and recorded replay](verification/receiver.md) for deadline and workload results.
