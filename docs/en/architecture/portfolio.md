---
spec_version: v2.0
---
# World capital allocation and strategy contribution

World W tracks each strategy's risk and actual capital use even when A and B use the same feature. The simulated profits and losses of C replaying an earlier period stay outside W's ledger. All numbers below are illustrative design assumptions.

## Planning and applying allocations

Concept ID: `CTRL-WORLD-ALLOCATION-TWO-STEP`

Freeze performance, volatility, correlation, common risk factors, available cash and inventory, and uncertain exposure using [inputs available](time.md) at allocation time. Record the cutoff, input versions, evaluation period and missing data. Defer increases when required inputs are missing or stale. Continue to account for existing obligations.

| Stage | Responsibility and result | Failure handling |
| --- | --- | --- |
| Plan | The world computes the gap between target limits and current usage, concentration risk, reduction order and projected costs. Link input and policy versions to the plan ID. | If correlation or cost estimates lack support, record assumptions and reasons for holding. |
| Apply | For an [approved](../contracts/core_loop.md) plan, recheck the expected allocation revision and account ledger before updating the limit revision. Return the applied revision and any excess. | Return the existing result for identical ID and content. Reject conflicting content or a stale base revision and replan. |

Record plan approval and limit application separately. [Reservations and fills](execution.md), position changes and settlement each need further evidence. If a limit falls from 6 to 3 while an order for 4 remains open, report an excess of 1. After a late fill of 1, usage of 1 and a reservation of 3 still total 4. Only confirmed cancellation of the remaining 3 restores available capacity to 2.

### Successive allocation control

The [allocation history](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/allocation_series.json) computes two strategy targets and applies the aggregate gross limit for one account and one market. The manual target in the single-plan rehearsal is checked separately from policy output. The initial order in the series belongs to A. A change to B’s limit never reallocates that order.

1. Pin all observations and policy inputs, units, currency, attribution rules, strategy order and baseline allocation and account versions per plan ID. Match holdings and reservations against existing obligations in this account. Preserve the inputs for a given source revision. Preserve both signed strategy targets and propose the sum of absolute values as the gross limit.
2. Approval checks the same scope, versions and target and fixes the cap. Installation is a separate event. Recheck current evidence and both baseline versions. Require replanning after an account change following approval. Neither approval nor installation sends orders.
3. Store the ID, limit and obligations immediately after installation and the account version in each receipt. On retry return the original receipt separately from current state. Do not restore old limits after applying a new plan. Reject different content under the same ID. Verify both input and result history on restart.

### Opting into maximum diversification

The [maximum diversification control](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/maximum_diversification.json) is an operator choice for recordings. The priority and defaults for the two strategies in `allocation@1` stay unchanged. The operator can evaluate one input with `portfolio/diversification` for comparison. Only `allocation@2` in `portfolio/allocation` records this policy's proposal, approval and installation against an account. The exercise cannot order or grant live authority. Also check [operator journal sizes and recovery after refusal](../verification/services.md).

1. **Selection and observations**. World first fixes strategy order, common USD capital base, risk budget and evaluation window. Each strategy supplies `recording` rows containing start, end, availability time, gross P&L and costs. Even at different trading frequencies, every strategy must cover the same contiguous, equally long periods in the same order. Availability must fall between period end and evaluation, with the last period ending within `ttl`. Exclude simulated P&L, mismatched currencies and capital bases. Never fill gaps with zero returns. Each selected strategy must have positive total net P&L over the window. If any fails, wait for a new selection.
2. **Estimator and objective**. Express each period's net P&L divided by capital in basis points. `sample@1` centers each column and divides the sum of outer products by the period count minus one to estimate covariance Σ. Volatility σ is the square root of its diagonal. [Shrinkage](https://econ-papers.upf.edu/en/onepaper.php?id=691) or time weighting would require separate estimator versions. The `mdp@1` objective maximizes the [diversification ratio](https://www.tobam.fr/wp-content/uploads/2014/12/TOBAM-JoPM-Maximum-Div-2008.pdf) `DR = (σᵀw) / √(wᵀΣw)`. Mean return affects eligibility only. Nonnegative weights apply only to capital assigned to strategies.
3. **Solution and constraints**. Set `y = w / (σᵀw)`, minimize `yᵀΣy` under `σᵀy = 1` and recover `w = y / sum(y)`. Enforce unit sum, nonnegativity, individual and group caps and one-way turnover `sum(abs(w − previous)) / 2`. Enter caps and turnover limits in units of the total budget. With positive definite covariance, solve for the equality and active constraints and verify every inequality. Compare small cases to a separate grid search. A coarse grid can miss the optimum.
4. **Precision and holds**. Round volatility down to 10⁻¹² bp and solve the linear systems and constraints with rationals. Decimal outputs ending in `_e12` are floored after multiplication by 10¹². Give residual units to the largest fractional remainders, breaking ties by strategy ID. Recheck caps, turnover and volatility budget after rounding. Use 2–16 strategies and more periods than strategies, up to 256. Return the reason and previous limits for zero volatility, an elimination pivot no larger than 10⁻¹² times the largest diagonal, infeasible constraints, exhausted search, inadequate input evidence or rounding violations. Never assume independence or approve expansion on a hold.
5. **Approval and attribution**. Policy version 2 pins both estimator and objective versions. Opening `initial_limits` must sum to the account limit. Only the latest installed limits can serve as `previous` within that fixed budget. The plan ID binds existing approval coordinates, input revision, evaluation time and the entire sample. Record selected order, period, versions, previous, continuous and assigned weights and limits, diversification ratio, risk, concentration (sum of squared weights), turnover and any hold reason. Even a held update blocks a new installation of an older plan. Separate approval binds the total and that specific proposal. Installation checks account and allocation versions again and keeps the existing order with the first strategy. Reducing its limit leaves outstanding obligations intact. Retries return the original receipt. Compute confirmed P&L and omission effects only in the ledger and replay below.

**Comparison procedure**. Compare three strategies to an independent solution, equal weights and inverse volatility. Use only A and C for the comparison with the existing policy that supports two strategies. Allocate once with common costs, delays and rebalance time and freeze limits for the next 12 periods. Seal post-fit inputs separately using a seed fixed by the commit that first adds this contract. Exclude the [sealed forward window](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/diversification_forward.json) from selection and tuning. Reset initial capital for each period and chain mark changes and net results without compounding to compute maximum drawdown. Risk is sample variance across the twelve net results. Compare net period P&L and risk, drawdown, weight changes, and omission replays with cash held or redistributed on the same initial capital. Synthetic results cannot change operational policy or confer live eligibility.

## Versions and attribution rules

Concept ID: `CTRL-REBALANCING-SCHEMA-HANDSHAKE`

Before application, the world and account ledger check plan schema version, account, market and strategy scope, currency, quantity units, rounding, valuation cutoff and attribution rule version. Reject plans the parties cannot interpret consistently. Link late fills to the original order and attribution rule version.

**Separate orders per strategy are the initial control.** Aggregate common exposure at the account. A joint order combines requests with matching side, price and terms. Internal netting separates opposing requests into an internal transfer and an external net order. Hold each candidate pending its own checks below.

### Rounding that takes back a confirmed allocation

Assume A, B and D request `(2, 1, 2)` minimum lots. Floor the proportional share of cumulative fills and assign the remainder one unit each in fixed order.

| Cumulative fills | Floors | After remainder | Change from prior row |
| --- | --- | --- | --- |
| 2 | (0, 0, 0) | (1, 1, 0) | — |
| 3 | (1, 0, 1) | (2, 0, 1) | (+1, −1, +1) |

The total balances, but B loses its confirmed lot. Reject this rule because it can reclaim inventory already used.

### Proposed fill sequence and ledger transition

1. Before dispatch fix requests `qᵢ`, minimum lot, tie order and rule version. Rank each strategy's unit `j = 1…qᵢ` by `(2j − 1) / (2qᵢ)` and merge in ascending order. Compare by integer cross multiplication with the fixed tie order. Exclude zero requests.
2. Attribute cumulative fill `f` by counting the first `f` entries. On `f → g` append only positions `f + 1…g`. Here the sequence is `A D B A D`. Cumulative attribution at 2 and 3 is `(1, 0, 1) → (1, 1, 1)`. One notice for 3 and notices for 2 then 1 agree.
3. On ordinary additional fills, attribution never decreases or exceeds the strategy's request. For each fill, **sum of attributed increments + unallocated increment = actual new fill quantity**. Normal sequence assignment leaves zero unallocated. Keep unknown orders or excess fills as account obligations and isolate them as unallocated for reconciliation. Record cost units and rounding separately per fill.
4. Apply identical fill IDs and content once. Reconcile gaps and conflicts. Cancelling unfilled quantity preserves confirmed attribution. Reverse or correct a fill through a separate entry referencing the original fill ID and adjustment evidence, then reconcile remaining quantities.

For `(8, 4)` the sequence repeats `A B A` four times. Even if B loses authority after 6 fills, the next 2 before confirmed reduction or cancellation still belong to A and B in the original sequence. Reconcile the venue's final cumulative fill at the amendment boundary first. Remove revoked units only from the **unfilled suffix** and record the remaining sequence and new revision. Hold aggregation if that boundary cannot be established. See the [executor revocation example](execution.md) and [bounded enumeration](../verification/assurance.md).

### Separate conditions for internal netting

Netting A's +8 against B's −4 produces an external request of +4. Recognize an internal transfer of 4 only with authority and available inventory on both sides, a reference price, costs and paired postings committed together. Record only notified external fills. Refuse netting if obligations and external leaves cannot be recovered after one side is revoked or a transition partially completes. Verify this independently of joint orders.

## Account reconciliation example

Concept ID: `PORTFOLIO-CONTRIBUTION`

Of a combined request for 8 from A and 4 from B, only 6 fill at 10 before confirmed cancellation of the rest. The sequence above gives 4 to A and 2 to B. This case assumes no further fills during cancellation. Split purchase fees of 0.60 into 0.40 and 0.20. A later sells 2 at 12 and pays 0.20. The closing mark is 11.50.

| Attribution | Closing quantity | Realized P&L | Change in unrealized P&L | Costs | Net P&L |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | 2 | 4 | 3 | 0.60 | 6.40 |
| B | 2 | 0 | 3 | 0.20 | 2.80 |
| Unallocated and common costs | 0 | 0 | 0 | 0.20 | −0.20 |
| World | 4 | 4 | 6 | 1.00 | 9.00 |

Assume initial cash of 1,000, net external deposits of 100, an opening position of 0 and settlement of all fills.

- Closing cash equals `1,000 + 100 − 60 + 24 − 1 = 1,063`.
- Closing net assets equal `1,063 + 4 × 11.50 = 1,109`. The change excluding deposits, `1,109 − 1,000 − 100 = 9`, matches world P&L in the table.
- Track open quantities as reservations. Distinguish pending receivables and payables and avoid counting amounts already included in positions or cash twice. Surface ledger discrepancies as unreconciled items and withhold final attribution until resolved.

## What changes if a strategy is removed?

Book P&L reflects allocations actually made. Marginal contribution compares world replays with and without the strategy over identical dates, inputs, opening capital and external cash flows. Hold the fill model, costs, latency and reallocation policy fixed within each comparison and recompute reservations and fills for each run.

The following illustrative report assumes a net result of 9 in the inclusion replay. Exclusion and standalone results require independent assumptions because the attribution table cannot determine them.

| Strategy | Standalone replay net P&L | Book attribution | Exclusion with freed capital held in cash | Marginal contribution | Exclusion with capital reallocated to remaining strategy | Marginal contribution after reallocation |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 12 | 6.40 | 7 | 2 | 8 | 1 |
| B | 8 | 2.80 | 4 | 5 | 12 | −3 |

With cash held, B contributes more than A. Under reallocation, B's contribution turns negative. Rankings sensitive to assumptions cannot justify automatic allocation. Marginal contributions need not add up to book P&L.

Report maximum drawdown, time above risk limits and opportunities rejected for lack of capital for each replay. Count opportunities missed due to [processing delay](../verification/replay.md) separately. Fill probability and market impact of unsent orders are unobservable, so estimated P&L stays outside the ledger.

## Multiple accounts and external reconciliation

For [institutional use](../contracts/core_loop.md) with a parent limit across accounts, independent account approvals are insufficient. If two accounts each request 6 against a desk limit of 10, the parent owner serializes conflicts or permits use only within previously charged delegations. Never allow a total of 12. This configuration is unsupported without parent authority and recovery evidence.

Reconcile external orders, fills, cash, inventory, fees and unsettled statements with internal records at startup, during operation and at close. Include unknown real orders and fills in account obligations and isolate them as unattributed. Record discrepancy amount, time, source, owner and correction evidence, then reconcile again. Block affected new exposure when capacity is uncertain. Exclude [simulated fills](../verification/replay.md) from real-account reconciliation.

## Test policy and minimum units

The [allocation exercise](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/rebalancing.json) fixes one policy for comparison. Future, stale, missing or ambiguous inputs cannot justify expansion. For a fixed source revision allocate integer units in decreasing order of positive performance divided by volatility, breaking ties by identifier. Nonpositive performance gives a zero target. Apply absolute target, risk budget divided by volatility, available sell inventory, the shared ceiling net of external obligations and affordable units. Apply an additional aggregate concentration cap for the same factor and direction with correlation of at least 7,500bp. Do not automatically offset opposite directions. Multiply the absolute difference from current holdings plus reservations to target by unit cost. Reduce excess first. A single return ranking cannot authorize application.

The [book exercise](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/world_book.json) uses USD cents, integer lots, an attribution sequence frozen per order and per-lot fees. Buys post inventory and payables. Sales reduce inventory and post receivables. Settlement changes only cash and the corresponding outstanding amount. Net assets equal cash plus receivables and marked inventory less payables. Realized gains use proceeds less historical cost. Deduct fees separately. Unidentified external activity enters an unassigned bucket only through the operational import path and blocks new exposure. Corrections retain the original record, responsible party and evidence. For the latest unsettled fill with no dependent activity, a correction with both quantity and fee zero reverses the full fill. The reference price must be nonnegative. Keep earlier fills and the latest mark and restore the open order quantity. Original fills require positive quantity. Corrections after settlement or dependent activity need separate reconciliation. Post reported common expenses and actual deposits and withdrawals once, even when cash is reserved. Exclude deposits and withdrawals from profit. Show any deficit as negative available cash and withhold reconciliation. A deposit that covers only part of the deficit preserves the reservation and the hold on reconciliation. Reject expenses and withdrawals beyond available cash in rehearsals. Both paths reject zero transfers. A matching statement does not establish ownership of unknown quantities. Rehearsal data cannot serve as actual account records.

The [exclusion replay](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/contribution.json) uses its own prices independent of the illustrative table above. Start with equal capital and reserve eligible quantities in arrival order. Idle cash preserves the original quotas. Reassignment gives the remaining strategy access to all capital. Assume timely orders fill at the given price up to permitted size. At intermediate valuation and settlement measure drawdown from peak assets net of external flows, time above the loss limit and opportunities and lots curtailed by capital. Show the hypothetical net result of missed deadlines separately. Standalone means running with full capital after removing the other strategy. Market impact and real queue position are outside the model.

In the [campaign exercise](../contracts/core_loop.md), individual approval sets a per-run ceiling. Commitment to activate charges that ceiling against the shared account. Rechecking the same run does not charge it again. If the account cannot cover the total, reject activation and retain prior approval and usage. Only after stop application and reconciliation release the excess over remaining holdings and reservations. A late fill moves a reservation to holdings without changing the total. Check costs and cash again at recording.

For statement imports the operator pins the source, account, units, opening balances, input order, request ID and expected revision. Retrying the same request returns its original receipt. A conflict or gap holds the whole request. Keep duplicates in the receipt history and apply them once to balances. Distinguish the source correction author and rationale from the importing operator. Recompute the book from intake history on inspection. This read and reconciliation path can never grant order rights or fund a rehearsal.
