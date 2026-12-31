# Implementation and verification after the design audit

Read the [initial findings](design_audit.md) with [current traceability](../architecture/implementation_traceability.md). The [verification record](progress.md) lists integration commits and CI results. Experiments below use fixed inputs and exclude live orders and field measurements.

## M47

The first [forecast input](../contracts/forecast.md) counterexample put `bidRise@1` directly on the feature port. All six cases requiring a [source and location](https://github.com/hyophyop/qmtl/issues/2248) returned `noncausal_input` with empty context. The kernel preserves the first offending path in operand validation order. The Rust command line now preserves that location too. Both installed clients submit a valid expression with the same key after six refusals. The refusals have no receipt. The corrected forecast is 2/3.

[Verification of existing behavior](https://github.com/hyophyop/qmtl/issues/2249) uses all-rise and all-fall samples of the 50 ms model. Scores are 1 and 0 with targets 8 and 0 respectively. Compare fractions and directions. A label is unavailable just before application. Grading after application leaves the original decision intact. [Forecast checks](forecast.md) cover hold, missing size, other model versions, reopening pre-correction results and revocation.

| Boundary | Check and scope |
| --- | --- |
| Compilation | GHC rejects the delayed expression used as a checked feature in `CoreFeature.hs`. `CoreMixed.hs` tests mixing observations. |
| Runtime | Check all 3,280 paths through depth eight and a pair of offending operands. `test/Time.hs` checks late pure Q41 computation, equal-valued Q42, independent inputs and deadline equality. |
| Transfer | For six refusals the full context costs 592 bytes on the internal pipe. Sending the operand path from the closed syntax costs 334 bytes, including newlines. Reconstruct the same public locations without extra round trips for valid submissions. |

Build a path only on refusal and stop at the first offending input. [M49](../roadmap.md#m49) covers simultaneous application across sources. The byte count does not establish lower latency or backlog.

```sh
cabal test all --test-show-details=direct
bash scripts/check_language.sh
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_forecast_ports.py tests/runtime/test_forecast.py tests/scripts/test_design_audit.py
bash scripts/check_install.sh
```

## M48

For [quantity targets and direct orders](https://github.com/hyophyop/qmtl/issues/2250) the additional buy is three both at three held with two open and at four held with one open. A fill applied to only one projection requires reconciliation. Cover sells, negative targets and conversion of −2,500 bp at an allocation of 1,000 and value of 60 per lot into −4.

Check [quote edits](https://github.com/hyophyop/qmtl/issues/2251) against the [order planning rules](../architecture/decision_algebra.md). The example replenishes one on `near` and proposes one on `far`. Withdrawal and changed terms return the IDs to cancel. Changing any of eight revisions invalidates the previous fingerprint. Read revocation blocks retrieval and the acceptance ledger stays empty. Caller-supplied obligations and authority versions grant no account access.

Resolve competing reasons for reconciliation in a single pass. Before and after this change all 3,600 internal replies matched byte for byte across three holdings, two fill states, five states per slot, two replenishment settings and twelve intents. Compare sorted changes for separate partial edits and one batch against the same snapshot. For two slots the cost fell from two exchanges and 1,016 bytes to one and 586 bytes. For 64 it fell from 64 and 45,804 bytes to one and 5,169 bytes, including both kernel line terminators. Elapsed latency and queue lag remain unmeasured.

```python
from scripts.dispatch_cases import case

data, expected = case("order_plans")
snapshot = data["snapshot"] | data["partial"]
intent = data["intents"]["two"]
proposal = session.preview_orders(snapshot, intent)
assert proposal["plan"] == expected["two_after_fill"]["plan"]
assert session.preview_orders(snapshot, intent, previous=proposal["binding"]) == proposal
```

```sh
PYTHONPATH=python uv run --locked python -m pytest -q -s tests/runtime/test_order_plans.py
cargo test --locked --manifest-path rust/qmtl-sdk/Cargo.toml --lib order_preview
bash scripts/check_install.sh
```

## M49

On [catalog extension](https://github.com/hyophyop/qmtl/issues/2252) the old interval ends at X@3 position 2. The new interval starts at X@3 position 3 and Y@2 position 1. Report mismatched schema, unit or timing only for authorized tag matches. Distinguish lookup failure from an empty result. Refuse dependency cycles and redefinitions of an immutable version.

The [per-source handoff](https://github.com/hyophyop/qmtl/issues/2253) runs in the DAG owner’s `subscription` recording. The [observation vector](../architecture/time.md) starts with history ends (2, 1). After receipt of X3 at the same instant, the first cut has receipts (3, 1) and applications (2, 1), selecting X2 and Y1. Only the next cut after applying Y2 correcting Y1 and then X3 selects X3 and Y2. Receipt ranks are (4, 5) and application ranks are (5, 4).

Losing the original position in storage used to quarantine a valid Y2 correction. Y2 retained its reference to Y1 with either publication order, when starting from history and when rereading after overflow. An ordinary publication omitting the reference was quarantined. Publishing X4 directly after X2 holds decisions. After verifying X2 and the tail [2, 4] in the same generation, publishing X3 and X4 and recovering leaves receipt at (4, 1) and application at (2, 1). Both modes restarted after the gap and after recovery. Matching consumers and producers in one ordered pass preserved 1,828 replies and 65 refusals across 1,893 histories.

[Gap and hold checks](https://github.com/hyophyop/qmtl/issues/2254) report missing intervals. Cover reversal, buffer overflow, comparison with stored history, generation change, clock and policy mismatch and damaged records. Restart the DAG owner with queued inputs and again after failed lookup in both modes. Retrying an earlier request returns only the current authorized view.

Reuse a matching result on retry after verifying journal integrity and request content. For a retry of the first request after the same 15 events, a cold reconstruction used one kernel exchange and 5,671 bytes. With the current result available the retry used zero exchanges and zero bytes on that pipe. This excludes HTTP and storage costs. Elapsed latency and queue lag remain unmeasured.

```sh
PYTHONPATH=python uv run --locked python -m pytest -q -s tests/runtime/test_observation_vector.py tests/runtime/test_subscriptions.py
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_handoff.py
```

## M50

Reproduce the [placement transition](https://github.com/hyophyop/qmtl/issues/2255) through the DAG operator’s `placement` recording. In the [control](../architecture/placement.md) B’s input 40 takes 13 μs against a limit of 12 μs, eliminating RR before pricing. LL costs (170, 170, 170) and II costs (150, 152, 148). Gain is 10 × 18 − 50 − 30 = 100. A remaining horizon of four windows prevents switching.

[Reuse checks](https://github.com/hyophyop/qmtl/issues/2256) distinguish permission to recompute, share and read independently. Check producer handoff, window restoration and remaining subscriptions following revocation. Compare each affected consumer’s entire prior row before allowing a new writer. Advancing to 42 invalidates that comparison. Ignore the former generation’s 42 and an early 43. Record the new generation’s 42 even without output. A changed fingerprint at Y@2 position 7 suspends publication before applying 42. Exercise mid-transition restart and retry after revocation in both modes.

For fixed rights and lineage, share one local computation check and one publication permission check per consumer. In a kernel recording with four readers and 64 layouts reviewed twice this lowers the number of authorization decisions from 512 to at most eight. Recheck per-reader delays, omissions and recovery in each trial. Responses were byte-identical on 1,037 unchanged cases. The new fingerprint conflict has a separate rejection test. Synthetic work counts leave remote placement qualification unmeasured.

With an initial residence of one window and a minimum of two, keep the plan in the same window and prepare the change in the next one. With five windows left at commit, II gains 10. With four, it would lose 8 and LL keeps publishing on generation 3. If time runs out or LI takes the lead with a gain of 20, withhold the generation for the warmed II and require a fresh review. A commit in the original window reuses the recorded review.

```sh
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_placement_handoff.py tests/runtime/test_placement.py tests/runtime/test_subscriptions.py
cabal test all
```

## M51

With `resources` the [shared recording account](https://github.com/hyophyop/qmtl/issues/2257) checks cash, inventory, maximum fees and gross traded quantity together. In the [spot control](../architecture/execution.md), out of 100 reserve 78 for six X purchases and two in fees for two Y sales. The sale reserves only Y inventory. After partial fills and final cancellation, cash is 100, payable 24, receivable 11 and available 76. After both settlements cash is 87, X inventory five, Y inventory one and gross fills three. Issuing a command does not change filled quantity.

- A contradictory fill at price 13 followed by cancellation reporting zero cumulative fills initially released 78. The reservation now persists pending reconciliation across handoff and restart. If the current generation confirms two fills and reconciles the remaining cancellation, available cash is 77. Confirming absence and final cancellation restores 100.
- The [execution boundary](https://github.com/hyophyop/qmtl/issues/2258) review uncovered an implementation gap in the adapter initially marked for verification. Distinguish an unsupported revision from a profile permitting new orders and cancellations without amendments. Check cancellation separately after an amendment refusal. A sale interrupted after 12 bytes on a local socket cannot be reissued. Following inquiry, a late fill and its settlement apply once.
- Keep only outstanding payments in the settlement index. When 40 partial fills on one order settle immediately in sequence, enumerating pending payments visits 40 entries across all steps, down from 1,640. In 585 histories with 6,120 steps without conflicts, the new disputes list was empty and prior fields matched. These are structural work counts. External venue costs, settlement and latency were not measured.

Before both owners confirm the same fill, a change in the fee for `buy1` from 1 to 0 and a new `buy2` both require reconciliation. With either owner first, publish `buy1` once after restart, leaving 52 reserved and 23 payable. Confirming the original `buy1` adds no decision. Confirming `buy2` separately leaves 39 reserved and 36 payable and allows settlement.

```sh
PYTHONPATH=python uv run --locked python -m pytest -q tests/runtime/test_account_resources.py tests/runtime/test_dispatch.py tests/runtime/test_dispatch_ordering.py tests/runtime/test_dispatch_mock.py tests/runtime/test_dispatch_path.py tests/runtime/test_ready_dispatch.py tests/runtime/test_placement.py
cabal test all --test-show-details=direct
```

## M52

- [#2259](https://github.com/hyophyop/qmtl/issues/2259) A world operator records plans, approvals and installations through the `allocation` action of `portfolio`. The gross policy target, obligations, source and both base versions must agree. P cuts capacity from six to three while retaining four reserved lots. One fills pending cancellation. Once the remainder is cancelled Q restores six. A retry returns historical proof separately from current account revision 16. Both modes restart the world just after approval. Invalid storage types, broken proofs and conflicting retries fail.
- [#2260](https://github.com/hyophyop/qmtl/issues/2260) Each of nine schema fields including units and attribution rule changes individually at all three steps. The original joint attribution holds over 28 splits into two late notices totalling up to six lots pending cancellation. A one-unit unassigned fee correction reduces NAV by one while preserving A, B and common costs. Sixteen combinations of cash, delay and exit price independently check all five runs for profit, drawdown, breach duration, missed opportunities and marginal contribution.
- Keeping the reviewed proposal as an immutable value eliminates plan and approval reconstruction at installation while retaining the version check. Success and refusal replies match byte for byte over 4,955 synthetic histories before and after simplification. A verified retry over 11 entries drops one kernel round trip to zero. Full replay takes 3,270 + 2,475 bytes including newlines in this example. Operator traffic and storage checks remain. The exercise covers a finite history of two strategies on one account, with no external orders or field measurements.

### Comparing maximum diversification with the existing policy

The World operator chooses the [inputs and constraints](../architecture/portfolio.md) for [#2273](https://github.com/hyophyop/qmtl/issues/2273). Send `input.sample` from `maximum_diversification.json` to the `diversification` action of `portfolio` for a read-only comparison. `continuous` describes the continuous solution and `assigned` the rounded allocation. In the `allocation@2` recording, World restarted immediately after approval and installed the result. Reducing the first limit from 350 to 270 preserved 320 reserved units and an excess of 50. Only after a fill of 15 and confirmed cancellation did outstanding quantity disappear. Retrying the first request after installing the second returned the original receipt and kept the latest limits.

We separated estimator choices in the [earlier weighting proposal](https://github.com/hyophyop/qmtl/blob/1fd37df7ac6ca0896abfd1a915040ff009acbb77/docs/ko/design/icebox/world_strategy_weighting_v1.5_design.md) from allocation rules. Sample covariance can be checked directly on the fixed inputs. EWMA and Ledoit–Wolf remain estimator candidates with different observation weights and shrinkage targets respectively. Risk parity and hierarchical allocation remain separate objectives. This policy optimizes the diversification ratio alone. We converted the proposed two-sided changes to one-way turnover and avoided further smoothing after constraint checks.

- Across 12 symmetric observations each strategy has net variance 20/11. With equal volatilities maximizing diversification minimizes variance. Give A and B weight x each and C weight 1−2x. Normalized variance is `7x² − 3.6x + 1`. The solution is `(9/35, 9/35, 17/35)`, or `(0.3, 0.3, 0.4)` with a 40% cap on C. An independent grid at intervals of 1/210 confirmed both. A separate search of the interior and each edge agreed on 208 optima and 176 infeasible cases across 384 inputs. Equal and inverse volatility weights assigned 350 units each. Maximum diversification assigned 270, 270 and 510.
- With half of 16 independent sleeves at their caps, checking all constraints and nonnegative multipliers allows the search to finish early. At ten strategies the number of points considered fell from 326 to six. At sixteen the search took nine points after previously exceeding the 512-point budget. Results for 1,800 variations of caps, turnover and correlations matched in all 884,297 response bytes. All 4,955 histories of the existing two-strategy policy also matched. Live network latency and backlog were unmeasured.

The [twelve sealed forward periods](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/diversification_forward.json) used A and C only. Each period began with 1,060,500 cents. Total fees for both legs were 252,000 cents per policy. Neither policy changed limits after the initial adjustment.

| Policy | Limits A and C | Initial turnover | Net P&L (cents) | Sample variance of P&L (cents²) | Maximum drawdown (cents) |
| --- | --- | --- | --- | --- | --- |
| Existing priority | 900 and 150 | 375 | +20,100 | 19,621,342,500/11 | 148,950 |
| Maximum diversification | 525 and 525 | 0 | −13,650 | 20,401,670,625/11 | 190,050 |

Maximum diversification reduced initial turnover on this path but produced a loss and a larger drawdown. Omission replays holding cash or redistributing it to the remaining strategy matched independent totals. These synthetic forward results belong to a recording. Operational defaults and live authority are unchanged.

### Recording operator evidence for placement and allocation

In the [independent controls](services.md) for [#2277](https://github.com/hyophyop/qmtl/issues/2277) the kernel accepted a 20,491-byte placement review and plans for 16 strategies of 11,211 bytes (32 periods) and 86,829 bytes (256 periods). The operator journal initially rejected them because it applied the control event limit to all evidence. In both modes we recorded the 256-period proposal and restarted World. Installation required separate approval. Once approved, eight strategies received 50 each and the rest 150 each. The first strategy retained its excess of 270 and reservation of 320. A retry returned the same receipt.

After restarting the DAG owner, only the candidate with a residual backlog for C lost eligibility among 64 candidates. Two separate reviews with 384 observations per consumer used 1,163,787 and 1,163,785 bytes. Adding the second to the replay exceeded 2 MiB. Both an oversized request and an oversized combined replay preserved the last publication state and allowed a smaller candidate set under the same request key. The digest now consumes each part in order without copying the entire evidence payload. All 264 journal digests matched the previous calculation.

```sh
cabal test all --test-show-details=direct
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.diversification_comparison
uv run --locked python -m pytest -q -W error tests/runtime/test_diversification.py tests/runtime/test_diversification_optimum.py
uv run --locked python -m pytest -q -W error tests/runtime/test_allocation_series.py tests/runtime/test_world_book.py tests/runtime/test_contribution.py tests/runtime/test_portfolio_service.py tests/runtime/test_rebalancing.py tests/runtime/test_observation_vector.py tests/runtime/test_placement_handoff.py tests/runtime/test_subscriptions.py
```

## M53

- [#2261](https://github.com/hyophyop/qmtl/issues/2261) [Trade and depth replay](../contracts/market_data.md) retains prints 7, 9 and 8 in check order. The first seven rows below reach update 48. Depth quantities are absolute and late bridges retain original receipt positions. Checks cover all 120 orders of five ranges, different batches with a common end, snapshot requests, crosses, conflicts and bounded recovery. Depth beyond covered levels and continuous trade history remain unproven.
- [#2262](https://github.com/hyophyop/qmtl/issues/2262) The DAG operator's `path_handoff` changes only [recorded routes](../architecture/network.md). Preparation and switching occupy seven slots until route 5 closes and six remain. Generation 1 of unselected route 7 cannot return. Switching on its identical first valid copy at generation 2 keeps update 41's expiry at 1,015µs. Both modes restart after preparation, switching and closing. The independent executor journal retains five reserved units, requires reconciliation and posts late fills without reissue. The service and handler share the operator-only command list.
- A start-ordered buffer and a priority queue keyed by check order replace repeated searches at a bridge. Draining 1,024 reverse-ordered updates after the final gap previously inspected 524,800 candidates. Each range now enters and leaves the queue once. Changing only the queue preserved all 2,906 replies. After fixing repeated overflow, 2,162 replays still matched byte for byte. Only the recovery threshold changed in 1,304 steps across 744 replays. After losing updates through 52, another overflow through 45 still blocks snapshots 45 and 51 and allows recovery at 52. A separate check covers unavailable empty trade input. Neither exercise connects externally, measures field performance or trades.

Integrating the [operator journal limits](services.md) exposed a failure on the 256th invalid quote of 8 KiB each. The prefix plus the configuration would exceed one transport request. Here the DAG owner replays the path choices locally. We removed the unintended `message_limit` on this path. No quote was selected and no kernel request was issued. The 257th event returned `buffer_limit` and restart recovered the 256th state.

```sh
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -q -W error tests/runtime/test_market_recovery.py tests/runtime/test_path_handoff.py
uv run --locked python - <<'PY' | uv run --locked python -m qmtl_runtime.market_recovery
import json
from scripts.dispatch_cases import case
source, _ = case('market_recovery')
print(json.dumps(dict(**source['scope'], channel='depth', rows=source['depth'][:7])))
PY
```

## M54

- [#2263](https://github.com/hyophyop/qmtl/issues/2263) In [per-input alignment](../architecture/sdk.md), an X quote triggers a decision. An absent Y quote at the same occurrence time or a late closed X bar holds each expression that reads it. Private writes, `buy` and the five named outputs read one previous state. Row 1 is preparation, X 42 is first valid at row 3, the 60,000ms bar is missing at row 5, and cancellation is pending at row 14. Reversing only the subtraction in `basis` originally left every first difference empty. Including outputs in comparison lets both SDKs locate 3 ticks versus −3 at row 3 in sync and async reads. Private state and commands agree.
- [#2264](https://github.com/hyophyop/qmtl/issues/2264) The [installed examples](../contracts/strategy_authoring.md) compare declarations across languages, refusal sites for 11 malformed bindings, missing capability before submission and all 18 rows on local and worker placements. After DAG interruptions at rows 1 and 3 the other SDK recovers the original receipt. The late fill for O8 and confirmation of cancellation C9 reduce reservations from 2 to 1 to 0. The duplicate fill has no effect. The review with missing inputs fails evaluation. The prepared variant becomes a candidate.
- Input validation walks an immutable expression just once when multiple writes and outputs share that object. For 733 paired cases the canonical declarations or errors and public traversal counts matched. With 32 writes and 32 outputs below, internal visits dropped from 32,705 to 512. Public traversal still visits 32,705 nodes and the declaration still takes 393,911 bytes. These counts describe authoring work and do not establish a processing deadline.

[Output declarations](../architecture/sdk.md) have the same shape during recovery and comparison. When an object with keys `basis`, `ticks`, `z` replaced a `[name, unit, expression]` array, Python initially read the keys in sequence and accepted it in both checks. Checking the declaration shape makes both SDKs reject the malformed receipt. The original remains readable. In Python, 96 valid combinations covered 1–32 outputs and three rotations of the units. Replacing one declaration at each position gave 1,584 rejections.

Both SDKs skipped declaration checks without a first decision difference. Each reader now parses each receipt's output list once. With an empty prefix, a complete self-comparison and different inputs, replacing either side with any of six malformed declarations yielded 36 refusals per language. A first difference does not require parsing the list again.

We combined 96 declarations from one to 32 outputs and three unit rotations with four responses, including a first decision difference. All 384 valid Python comparisons stayed valid. Replacing each declaration in turn on either side with an object in the same key order produced 12,672 mutations. The earlier reader accepted 9,504 of them. The corrected reader refused all. Each valid response checks at most 64 declarations with no extra replays or service calls.

A receipt can be read before any comparison or decision. Fresh sessions looked up evaluations and simulations by request ID. Each of the four readers had accepted 12 invalid replies from six list changes at acceptance. Lookup and recovery now use the same declaration checks. We also changed the IR version and operation kind and tried 33 outputs, both at acceptance and after completion. Each synchronous and asynchronous Python and Rust reader rejected 40 invalid replies and read 12 valid replies, including older strategies without outputs and fresh reads immediately after rejection. Each reply needs one pass through its declaration list regardless of row count. Python also read all 192 valid receipts with 1–32 declarations and three unit rotations. It rejected 19,008 changes to a single shape, name or unit and 3,162 duplicate names.

Rust had missed `desk.half_edge` when only a named output used it. Including named expressions in [first-use order](../architecture/sdk.md#strategy-features) lets both SDKs bind it once at `/decision/outputs/0/2`. Rows 3, 5, 11 and 14 map 3, −1, 2 and 3 ticks to 1, −1, 1 and 1 ticks. No calls occur on unready rows. Plan checks cover operations in unselected branches and reject omissions, reordering and duplicates.

```sh
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -q -W error tests/test_aligned_outputs_contract.py tests/runtime/test_aligned_outputs.py
cargo test --locked --manifest-path rust/qmtl-sdk/Cargo.toml --lib -- equal_decisions_still_require pending_receipts_check bindings_follow_first_use
bash scripts/check_install.sh
uv run --locked python - <<'PY'
from qmtl import full, on, quote, state, ticks
x = quote("X")
g = x.bid >= ticks(4)
for _ in range(7):
    g = g & g
r = on(x)
for i in range(32):
    r = r.update(state("state" + str(i), False), g).observe("value" + str(i), g)
p = r.emit(full())
print(sum(1 for _ in p.expressions()), sum(1 for _ in p._walk(for_validation=True)), len(p.export()))
PY
```

## M55

- [#2265](https://github.com/hyophyop/qmtl/issues/2265) With 7 charged, 2 held and 3 reserved, the [recording limits](../architecture/execution.md) leave 2 for new exposure. A fill of 1 leaves 2 available. Confirmed cancellation raises it to 3. Reductions check the outstanding amount on the original order. The cases distinguish the World decision from final executor refusal at and after each deadline, at approval expiry and with missing channel, prior evidence or recovery. The 1,024th event blocks further exposure while leaving room for stop, application and reconciliation.
- [#2266](https://github.com/hyophyop/qmtl/issues/2266) The [observation exercise](campaign.md) checks omission of each of 22 coordinates, gaps, changes of role, policy, model or account, and rollback. Restoring the original policy and restarting World leaves the old approval inactive. Approval, verification, activation, application and reconciliation never repeat the order. Across overlapping strategy, account and World stops, 1 remains reserved after application and reconciliation until notice F8 brings it to 0.
- Fixed-clock histories of 1, 16 and 64 events preserved all 330 results across decisions, retries, conflicts, stale cuts and final history seals. For the last new event in the 64-event case, kernel calls fell from 3 to 2 and framed request and response bytes from 73,815 to 49,470. Skipping a prior decision read where it cannot affect the action preserves validation of the entire history. No external latency or real trading was tested.

- In both modes we requested approval before activation with a gap, an unqualified path, an unreconciled ledger or revoked authority. Each refusal matches lookup and leaves the revision and evidence intact. Both modes initially hid revocation as `invalid_input`. The kernel response now preserves `revoked` and the operator sees how to supply a healthy observation and approve again. These two steps alone do not enable exposure.

We tried all 16 combinations of continuity, route qualification, reconciliation and authority, then restored all four on the next observation. At each observation we varied the four actions, start time, exact deadline and one nanosecond after it, and all eight combinations of prior input, connectivity and recovery. The World blocked 720 of 3,072 cases. The executor blocked another 2,028 of the 2,352 admitted cases. Both checks passed in 324 cases. All eight combinations with revoked authority still needed reapproval after a healthy observation. The other seven fault combinations needed revalidation. These were recording decisions with no order transmission.

```sh
cabal build exe:qmtl-kernel
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -q -W error tests/runtime/test_campaign{,_risk,_governance}.py
```

## M56

- [#2267](https://github.com/hyophyop/qmtl/issues/2267) We followed [one run](../contracts/core_loop.md) from data readiness through stop reconciliation and a late fill. Seven inputs include insufficient history, a quote gap, changed rules or build, and replay without nomination. Simulated fills remain separate from ledger postings. After stop reconciliation O8 still has one unit open. Receipt of F8 raises owned units from one to two and clears the open unit.
- The Python reader initially accepted seven edits to nomination evidence. After fixing that, we reproduced twelve changes to earlier delivery order or approval details and twelve more involving mismatched review scope, renewal or expiry. Both SDKs check prior applications and reconciliations, the limit on renewal, review coordinates and recorded event times. Withdrawal remains available after expiry.
- Initially, each synchronous and asynchronous reader in Python and Rust rejected 51 contradictions in 97 replies derived from 14 states across restarts. The 46 valid replies include an older format with no summary and a withdrawal at the expiry boundary. This check establishes consistency within a reply.
- We also pair M6 and M46 archives by SDK, mode and scenario. Across eight combinations and 24 runs, 404 judgment rows, orders and states match. The first difference in the delayed withdrawal scenario is at 22. These records describe the earlier builds and establish no timing claim for a new build.
- [#2268](https://github.com/hyophyop/qmtl/issues/2268) Two projects used the same definition and request key in each of the local and distributed modes. After losing the final byte of a submission reply and restarting the gateway, the reader recovered the receipt. Concurrent project reads, distributed guests reading one run, revocation and restoration of read access, DAG and World restarts, and reopening from the other language left one receipt per project, zero resubmissions and zero live orders.
- Python now compares decoded evidence with strict array, object, numeric and boolean types. Nine stages and 2,020 cases varying values, field presence and key order retained their earlier decisions. Temporary comparison encodings for the nine stages fell from 18 JSON buffers totaling 6,044 bytes to zero. This comparison excludes transport bytes, elapsed time and backlog.

- Each new lookup walks past approvals, observations, deliveries and executor generations in order once. Initially 29 of 66 decisions disagreed on cases including regressing observations, missing reapproval after revocation, clocks and roles. The readers now distinguish 12 valid histories from 54 contradictions. This requires no extra kernel calls or reply fields.
- From five points before approval through reconciliation, we added two observations with six choices each, an optional healthy observation and one of seven final actions. The kernel and the history check agreed on 2,520 cases covering 13,860 events, with 934 accepted and 1,586 refused. After 1,024 events only withdrawal and its two delivery steps fit.
- Changing the assessment record and summary together initially hid 10 contradictions. The first fix also rejected a valid gap report. We added interrupted evaluation after successful history preparation to the [expected cases](../contracts/core_loop.md) and corrected the reader.

- Both SDKs accepted nine stale active indications after reconciliation despite a final hold or a full ordinary review log. The existing pass over the events now checks the outstanding hold and total count. We read 360 observation prefixes and rejected 584 separate edits of the active flag or reason across the 292 restricted prefixes. At this stage each installed synchronous and asynchronous reader in Python and Rust accepted 62 of 162 replies and rejected 100 contradictions. Admissible cases include completed rechecks, completed renewals and 1,023 ordinary events. At 1,024 events new exposure is blocked, while withdrawal, application and reconciliation remain available.
- Replaying identical replies against both installations changed only nine contradictions to refusals in each reader and preserved the other 153 results. Each side used 163 lookups including reopening, 9,143 request bytes and 3,679,560 response bytes in this comparison. Response sizes can vary across independent runs.

- [#2280](https://github.com/hyophyop/qmtl/issues/2280) Even when both translations change together, the original rule, category, issue, design and code path must match the archive. We fixed five edits that had passed unnoticed and a GitHub query that ran before the contradiction was detected. [Independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/roadmap_audit.json) cover wording and ordering, moving a milestone along with its roadmap entries, and incomplete archives. A copy without Git history or external commands reported the same 42 items. Replacing a rule stopped the report before totals were printed. Restoring it recovered identical JSON. Present status can still change independently of the archive.

- For [slot obligations in #2267](../contracts/core_loop.md), changing both a reservation key and the summary could hide an order still open in the ledger. Both SDKs check each run’s postings against account links in recording order. A slot persists after withdrawal and only returns unused capacity on reconciliation. Four slots use identical order, fill and cancellation names in the [two-lot cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/world_lifecycle.json). After one lot fills the other stays reserved until final cancellation. After a full fill, a final notice consumes no additional lots.
- Each synchronous and asynchronous reader in installed Python and Rust accepted 71 valid replies and rejected 207 contradictions in 278 observations from 18 account states. We tested 36 edits to the ledger, allocation and postings with each of the current and earlier summary formats. Replaying identical replies before and after the fix changed only the 62 incorrect acceptances per reader. All readers made 296 lookups including reopens, sending 16,591 bytes and receiving 4,467,684 bytes in this comparison. None changed a recording or sent an order.

- Before activation and after stop reconciliation, the grant must cover the opening lot plus the peak sum of usage and reservations in a simulation row. Renewals retain the limit, so the reader scans the rows once per run. For a peak requirement of five, the World and the reader admitted exactly 5 through 12 among limits from 0 to 13. Each installed synchronous and asynchronous reader in both SDKs accepted 68 restart cases and rejected 120 contradictions out of 188. Only 16 erroneous acceptances changed on identical replies. Each reader made 189 lookups with 10,599 request bytes and 4,110,890 response bytes in both versions.
- Replaying F8 twice each on O8 and O10 had made the recording unreadable. Counting once per order confirmed two fills and three lots held. After withdrawal, notices with matching names on multiple orders require the original request. We rejected an unrecorded order, and reconciliation survived a World restart without counting a fill twice. The readers also rejected lowering the opening quantity, slot ledger and reported holdings together or settling one sibling fill twice under the same name.
- Each of the four installed readers accepted 75 replies and rejected 227 contradictions across 19 account states. In the paired comparison only the two-order case used a prior format to establish a handle in both versions. On the same subsequent inputs each reader recovered four valid replies and rejected 12 more contradictions. Both versions made 321 lookups including reopens with 17,991 request bytes and 4,887,533 response bytes per reader. These are local input sizes. External latency and exchange fills were not measured.

```sh
cabal build exe:qmtl-kernel
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)" PYTHONPATH="$PWD/python"
uv run --locked python -m pytest -q -W error tests/runtime/test_campaign{,_sdk}.py tests/scripts/test_design_audit.py tests/scripts/test_campaign_evidence.py
uv run --locked python -m pytest -q -s -W error tests/runtime/test_campaign_risk.py tests/runtime/test_recording_summary.py
uv run --locked python -m scripts.roadmap_status --design-only --audit
bash scripts/check_install.sh
```
