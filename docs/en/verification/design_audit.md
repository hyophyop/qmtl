# Design audit after M46

At [d4c2fd54](https://github.com/hyophyop/qmtl/commit/d4c2fd54c30bc8ded93f80bd25535c74981d23f7), 42 rules in the [traceability table](../architecture/implementation_traceability.md) were `partial`. **Implementation** covers 21 rules missing an input, transition, refusal or recovery path. **Verification** covers 21 behaviors requiring additional evidence. Implementation work also needs tests. Record newly discovered defects with the milestone that finds them.

Detailed review found **22 implementation gaps and 20 verification gaps**. The arrow marks the single correction. The report separates the initial classification (`initial`), work identified on review (`required`) and current traceability status (`current`). The `--json` report includes all three counts under `audit_totals`.

The initial classification below links each rule to its design, baseline source and [roadmap](../roadmap.md) issue. See traceability for current scope and regression tests and the [verification record](progress.md) for merges and reproduction. Field measurements are excluded. Recorded and synthetic inputs do not establish exchange latency, live fills or production qualification.

Compare initial findings and current status by issue with `uv run --locked python -m scripts.roadmap_status --design-only --audit`. Omit `--design-only` to include GitHub. See [results by stage](design_results.md) for counterexamples and reproduction.

By M56 all 42 original rules had linked implementations and tests. The table counts rules by the work identified during detailed review. [#2258](https://github.com/hyophyop/qmtl/issues/2258) moved to implementation because adapters supporting only new orders and cancellations also needed to handle unsupported amendments.

| Results and reproduction steps | Implementation | Verification |
| --- | ---: | ---: |
| [M47](design_results.md#m47) Causality of forecast inputs and decisions | 1 | 10 |
| [M48](design_results.md#m48) Signed targets and per-slot order plans | 6 | 0 |
| [M49](design_results.md#m49) Dynamic discovery and multi-source handoff | 3 | 1 |
| [M50](design_results.md#m50) Sharing and placement changes by consumer | 1 | 1 |
| [M51](design_results.md#m51) Account reservations and execution boundaries | 2 | 3 |
| [M52](design_results.md#m52) Successive allocations and contribution reconciliation | 1 | 2 |
| [M53](design_results.md#m53) Trade and depth recovery and route replacement | 2 | 0 |
| [M54](design_results.md#m54) Composed strategies with bars across markets | 2 | 1 |
| [M55](design_results.md#m55) World reevaluation and approval scope | 3 | 0 |
| [M56](design_results.md#m56) World lifecycle and installed recovery checks | 1 | 2 |

## M47 · Causality of forecast inputs and decisions

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`PRIN-LANGUAGE-GUARANTEES`](../architecture/design_principles.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Observation.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Observation.hs) Cut markers and bar selection have compile failures and D3 checks. | Distinguish compiler rejection from runtime validation at the new boundary. |
| [`CAP-FEATURE-EXTRACTION`](../architecture/architecture.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) Feature validation restricts evaluation to supplied quotes. | Compare nested and simple features on a fixed quote without source access. |
| [`CAP-LABELING`](../architecture/architecture.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) Labels carry target and application times. | Test fitting and grading on both sides of release. |
| [`CAP-INFERENCE`](../architecture/architecture.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) Inference checks training lineage and model availability. | Check equality at completion, other revisions and unseen bins. |
| [`CAP-DECISION`](../architecture/architecture.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Definition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Definition.hs) Strategies produce decisions from read-only inputs. | Repeat a decision and check for changes to the ledger or issuance. |
| [`DEC-SCORE`](../architecture/decision_algebra.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) The 50 ms rise score uses integer ratios. | Check target, horizon, endpoints and policy thresholds with independent fractions. |
| [`DEC-DIRECTION`](../architecture/decision_algebra.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Decision.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Decision.hs) All four directions and missing sizing are represented. | Contrast hold, flatten and absent sizing with identical holdings. |
| [`SEM-CAUSAL-STREAM`](../architecture/semantic_types.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Observation.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Observation.hs) Late pure results are checked against the frozen input. | Distinguish equal Q41 and Q42 values, late independent inputs and exact deadlines. |
| [`SEM-DELAYED-STREAM`](../architecture/semantic_types.md) | Implementation [#2248](https://github.com/hyophyop/qmtl/issues/2248) | [Training.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Training.hs) Storage and casts retain causality but forecast refusal loses source and port. | Preserve the first offending port and delayed source through the kernel and both SDKs. Allow later applied fills as observations. |
| [`SEM-IMMUTABLE-ARTIFACT`](../architecture/semantic_types.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [forecast.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/forecast.py) Corrections and reopening use digests and ancestor checks. | Recheck timing, revisions and read access across corrected and prior results. |
| [`SEM-DECISION-VALUE`](../architecture/semantic_types.md) | Verification [#2249](https://github.com/hyophyop/qmtl/issues/2249) | [Definition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Definition.hs) Run history binds the strategy and decision position. | Check that replanning and refusal preserve the decision and grant no authority. |

## M48 · Signed targets and per-slot order plans

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`DEC-POSITION-TARGET`](../architecture/decision_algebra.md) | Implementation [#2250](https://github.com/hyophyop/qmtl/issues/2250) | [Definition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Definition.hs) Quantity targets lack signed positions and conversion evidence. | Pin signed or weighted targets with allocation, mark, units and rounding. |
| [`DEC-ORDER-INTENT`](../architecture/decision_algebra.md) | Implementation [#2250](https://github.com/hyophyop/qmtl/issues/2250) | [Decision.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Forecast/Decision.hs) Forecast limits exist but direct intent lacks a planner entry. | Validate direct limit side, size, price and expiry. Refuse unsupported types and repeated coverage. |
| [`DEC-QUOTE-INTENT`](../architecture/decision_algebra.md) | Implementation [#2251](https://github.com/hyophyop/qmtl/issues/2251) | [Definition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Definition.hs) Preset bids cannot express all multi-slot condition changes. | Separate full, partial and explicit withdrawal and reject duplicate or foreign slots. |
| [`PLAN-POSITION-PLANNER`](../architecture/decision_algebra.md) | Implementation [#2250](https://github.com/hyophyop/qmtl/issues/2250) | [Planner.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Planner.hs) Buy deficit logic misses signed reversals and multiple working orders. | Match two-sided leaves by fill watermark and reconcile mixed or uncertain evidence. |
| [`PLAN-QUOTE-PLANNER`](../architecture/decision_algebra.md) | Implementation [#2251](https://github.com/hyophyop/qmtl/issues/2251) | [Planner.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Planner.hs) Single-quote changes lack policy-dependent replenishment and rechecks. | Carry state and grant preconditions for each keep, supplement and cancel-first change. |
| [`CAP-EXECUTION-PLANNING`](../architecture/architecture.md) | Implementation [#2251](https://github.com/hyophyop/qmtl/issues/2251) | [Planner.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Planner.hs) Strategy branches lack a common read-only path for all intent kinds. | Plan from explicit inputs and reject stale preconditions without reserving or issuing. |

## M49 · Dynamic discovery and multi-source handoff

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`GRAPH-TAGQUERY`](../architecture/computation.md) | Implementation [#2252](https://github.com/hyophyop/qmtl/issues/2252) | [Discovery.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Discovery.hs) Tags and membership work over an initial catalog with limited discovery failure handling. | Check schema, units, timing and rights on catalog changes. Distinguish failed and empty lookups. |
| [`TIME-HISTORY-HANDOFF`](../architecture/time.md) | Implementation [#2253](https://github.com/hyophyop/qmtl/issues/2253) | [Stream.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Stream.hs) A single stream cannot recover a vector of boundaries and global application order. | Verify each high-water mark and buffered suffix across corrections, session changes and restarts. |
| [`CAP-OBSERVATION`](../architecture/architecture.md) | Verification [#2254](https://github.com/hyophyop/qmtl/issues/2254) | [evidence.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/evidence.py) Receipts, applications and gaps are distinct. | Check both positions and missing ranges across simultaneous sources and gaps. |
| [`TIME-OBSERVATION`](../architecture/time.md) | Implementation [#2253](https://github.com/hyophyop/qmtl/issues/2253) | [Observation.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Observation.hs) Individual cuts omit a combined receipt, application and policy vector. | Freeze simultaneous inputs in applied order and isolate incompatible clocks or policies. |

## M50 · Sharing and placement changes by consumer

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`GRAPH-REUSE`](../architecture/computation.md) | Verification [#2256](https://github.com/hyophyop/qmtl/issues/2256) | [Identity.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Placement/Identity.hs) Context, lineage, rights and producer epochs are checked. | Test computation, publication and independent reads under revocation, handoff and window restoration. |
| [`PLAN-COMPUTE-PLACEMENT`](../architecture/placement.md) | Implementation [#2255](https://github.com/hyophyop/qmtl/issues/2255) | [Choice.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Placement/Choice.hs) Enumeration and cost scoring lack a transition tied to per-consumer evidence. | Screen deadlines, mandatory inputs, recovery and expiry before cost and recheck after warming. |

## M51 · Account reservations and execution boundaries

Detailed review reclassified `CAP-EXECUTION-ADAPTERS` as an implementation gap. See the [unsupported amendment and interrupted write control](design_results.md#m51). The table preserves the initial classification.

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`CAP-EXECUTION-STATE`](../architecture/architecture.md) | Verification [#2258](https://github.com/hyophyop/qmtl/issues/2258) | [Account.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Account.hs) Account state owns leaves, reservations, usage and generations. | Reconcile obligations under fill and cancel orderings, retries and handoff. |
| [`CAP-EXECUTION-ADAPTERS`](../architecture/architecture.md) | Verification→Implementation [#2258](https://github.com/hyophyop/qmtl/issues/2258) | [Venue.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Venue.hs) The recording adapter distinguishes rule versions and uncertain dispatch. | Test unsupported amendments, partial writes, no resend, inquiries and late notices. |
| [`EXEC-RESERVATION`](../architecture/execution.md) | Implementation [#2257](https://github.com/hyophyop/qmtl/issues/2257) | [Account.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Account.hs) Lot limits and joint examples lack a combined cash, fee and sellable inventory reservation. | Check balances atomically and conserve them through fills, cancellations, reconciliation and handoff. |
| [`SEM-MUTABLE-EXECUTION-STATE`](../architecture/semantic_types.md) | Verification [#2258](https://github.com/hyophyop/qmtl/issues/2258) | [Account.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Account.hs) Strategy and account state have separate owners. | Test isolation across shared features, other strategies and replay. |
| [`SEM-COMMAND-VALUE`](../architecture/semantic_types.md) | Verification [#2258](https://github.com/hyophyop/qmtl/issues/2258) | [Venue.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Execution/Venue.hs) Single-use permits and separate fill notices exist. | Check revocation, expiry, epoch changes and redelivery without booking issued lots as fills. |

## M52 · Successive allocations and contribution reconciliation

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`CTRL-WORLD-ALLOCATION-TWO-STEP`](../architecture/portfolio.md) | Implementation [#2259](https://github.com/hyophyop/qmtl/issues/2259) | [Limit.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Portfolio/Limit.hs) Target calculation and one-plan installation lack a shared history across successive approvals. | Bind approval to planned targets, recheck both revisions and recover original receipts on late retries. |
| [`CTRL-REBALANCING-SCHEMA-HANDSHAKE`](../architecture/portfolio.md) | Verification [#2260](https://github.com/hyophyop/qmtl/issues/2260) | [Limit.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Portfolio/Limit.hs) Installation compares units, currency, revisions and scope. | Mutate each field and check the original attribution on late fills during cancellation. |
| [`PORTFOLIO-CONTRIBUTION`](../architecture/portfolio.md) | Verification [#2260](https://github.com/hyophyop/qmtl/issues/2260) | [Comparison.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Portfolio/Comparison.hs) Posted attribution and fixed-tape exclusion runs are separate. | Reconcile totals, unassigned amounts, corrections, cash and reallocation, drawdown, breaches and misses. |

## M53 · Trade and depth recovery and route replacement

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`CONTRACT-MARKET-DATA`](../contracts/market_data.md) | Implementation [#2261](https://github.com/hyophyop/qmtl/issues/2261) | [market_stream.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/market_stream.py) Shared top-of-book, trade comparison and depth ranges lack complete payload recovery. | Replay recorded-format trades, snapshots and depth updates. Refuse unsupported continuity. |
| [`PLAN-NETWORK-PATHS`](../architecture/network.md) | Implementation [#2262](https://github.com/hyophyop/qmtl/issues/2262) | [path_transition.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/path_transition.py) Fixed reception and dispatch lack recovery through a chosen replacement. | In isolation, carry overlap budgets, generations and picks across failure without extending expiry or reissuing. |

## M54 · Composed strategies with bars across markets

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`SDK-STRATEGY-IR`](../architecture/sdk.md) | Implementation [#2263](https://github.com/hyophyop/qmtl/issues/2263) | [Protocol.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/app/Protocol.hs) Single-market bars and two-market alignment cannot yet be combined. | Lower closed bars, market roles and triggers consistently across SDKs and locate invalid bindings. |
| [`SDK-AUTHORING`](../contracts/strategy_authoring.md) | Verification [#2264](https://github.com/hyophyop/qmtl/issues/2264) | [gateway.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/gateway.py) Installed examples support submission, continuation, reading and cross-language use. | Submit one definition across languages and placements and check first hold, recovery, review and account obligations. |
| [`SDK-COMPOSITION`](../architecture/sdk.md) | Implementation [#2263](https://github.com/hyophyop/qmtl/issues/2263) | [Composition.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Strategy/Composition.hs) Cross-market windows and readiness of dependent outputs are restricted. | Compose private state and named outputs, hold only missing dependencies and reproduce the transition after restart. |

## M55 · World reevaluation and approval scope

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`CAP-RISK-POLICY`](../architecture/architecture.md) | Implementation [#2265](https://github.com/hyophyop/qmtl/issues/2265) | [Policy.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Portfolio/Policy.hs) Limits and dispatch checks lack a shared derivation of action deadlines and remaining exposure. | Derive distinct exposure, reduction, inquiry and reconciliation bounds and preserve final executor refusal. |
| [`CTRL-CAMPAIGN-TICK`](../contracts/core_loop.md) | Implementation [#2265](https://github.com/hyophyop/qmtl/issues/2265) | [Campaign.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Control/Campaign.hs) Recording checks lack a full evidence-change and per-executor suspension history. | Apply a cause once and require fresh evidence after gaps, expiry and policy changes. |
| [`CTRL-LIVE-PROMOTION-GOVERNANCE`](../contracts/core_loop.md) | Implementation [#2266](https://github.com/hyophyop/qmtl/issues/2266) | [Review.hs](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/core/Qmtl/Control/Review.hs) Author separation and recording approval leave D4 expansion, rollback and silent executors open. | Pin approval coordinates and roles, require fresh approval on expansion or rollback and report obligations by stop scope. |

## M56 · World lifecycle and installed recovery checks

| Rule | Initial finding | Baseline and behavior | Acceptance condition |
| --- | --- | --- | --- |
| [`CAP-RUNTIME-MODES`](../architecture/architecture.md) | Verification [#2268](https://github.com/hyophyop/qmtl/issues/2268) | [kernel.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/kernel.py) Local and guest startup, teardown, access and errors are implemented. | Exercise restarts, concurrent sessions and truncated responses without fallback or resend. |
| [`CONTRACT-CORE-LOOP-GOLDEN-PATH`](../contracts/core_loop.md) | Verification [#2268](https://github.com/hyophyop/qmtl/issues/2268) | [kernel.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/kernel.py) Submission, retries, reauthorization and withdrawal are connected. | Follow one definition across receipt loss, review, suspension and rereading with outstanding obligations. |
| [`CONTRACT-WORLD-LIFECYCLE`](../contracts/core_loop.md) | Implementation [#2267](https://github.com/hyophyop/qmtl/issues/2267) | [recording.py](https://github.com/hyophyop/qmtl/blob/d4c2fd54c30bc8ded93f80bd25535c74981d23f7/python/qmtl_runtime/recording.py) Recording stages lack a unified trail of evaluation, nomination, approval and reconciliation. | Distinguish passing from nomination and link inputs, evaluation, simulation, policy, current application and obligations. |
