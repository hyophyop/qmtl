---
spec_version: v2.0-draft
---

# From decisions to proposed order changes

Strategies A and B in world W read the same spread. Here A extends the [SDK example](sdk.md) with the shared feature and targets eight units. B expands the single buy slot to two prices with a desired open quantity of two per slot. They produce different values downstream of the shared feature. **The strategy expresses a desired outcome and the planner calculates the changes required from current state.** The [executor](execution.md) decides whether to send.

## Five values a strategy can express

Bind each value derived from [eligible inputs](semantic_types.md) to the strategy, market, decision ID, applied observation versions and policy version. Choose values by purpose. A strategy need not pass through all five.

### Score

Concept ID: `DEC-SCORE`

Specify the predicted outcome, units, scale and horizon. A fill probability of 0.6 within the next second is an estimate under those conditions. A probability must be finite and within the inclusive range from zero to one. Converting a score to direction or quantity requires thresholds and a conversion policy.

### Direction

Concept ID: `DEC-DIRECTION`

Distinguish increasing, reducing, holding and flattening. Holding creates no instruction to reduce inventory. Flattening maps to a target quantity of zero. Without a sizing rule for an increase or reduction, return a reason and issue no proposal.

### Position target

Concept ID: `DEC-POSITION-TARGET`

Express desired final inventory or a target weight. When converting a weight to quantity, pin the [world allocation](portfolio.md), valuation price, conversion units and rounding policy. The target quantity may be signed.

### Individual order intent

Concept ID: `DEC-ORDER-INTENT`

Specify side, positive quantity, order type and validity conditions. A limit order needs a valid price in ticks. Reject unsupported order types explicitly. The planner may consume an order intent directly but cannot use it to justify reissuing an order without accounting for the remaining quantity.

### Quote set intent

Concept ID: `DEC-QUOTE-INTENT`

Specify the desired price, **quantity to remain open** and conditions for each slot the strategy manages. Distinguish replacing a complete set from updating individual slots. Omitted managed slots in a full replacement are withdrawal candidates. Unmentioned slots in a partial update stay unchanged. Reject two assignments to the same slot.

## Planner inputs and results

### Position planner

Concept ID: `PLAN-POSITION-PLANNER`

If A targets eight units, holds three attributed units and has two open buy units contributing to that target, the additional buy candidate is `8 − 3 − 2 = 3` units. When one open unit fills, recompute with four held and one remaining. The candidate is still three.

This example assumes valid outstanding quantities in one direction. For conflicting open orders or an uncertain submission outcome, check existing obligations before proposing changes. Request reconciliation if state remains uncertain.

Check [fill application evidence](execution.md) across holdings and remaining size. Updating only remaining size gives `(3, 1)` and a spurious candidate of 4. Updating only holdings gives `(4, 2)` and a spurious candidate of 2. In either case request reconciliation without committing a change.

### Quote planner

Concept ID: `PLAN-QUOTE-PLANNER`

Compare B’s intent with the order snapshot by slot.

| Current state | Desired state | Proposal |
| --- | --- | --- |
| Two remaining at four ticks | Same price, remainder and conditions | Keep the order and its priority |
| One remaining at four ticks after a partial fill | Two remaining at four ticks | Distinguish the shortfall of one from the open unit and propose replenishment or replacement |
| Cancellation pending at four ticks | Two remaining at five ticks | Retain unresolved exposure and recheck replacement conditions |
| Empty | Explicit withdrawal | No change |

Attach the observed state version and preconditions to each slot proposal. Reevaluate from the new state if fills or authority changes invalidate the assumptions. Venue capabilities and policy determine whether replenishment or replacement is allowed.

## Boundaries expressed in types

Validate units and allowed ranges before constructing internal values from quantities and prices supplied via the [Python and Rust SDKs](sdk.md). The provisional Haskell design represents planners as pure functions.

```haskell
data Plan = Keep | Reconcile Reason | Change (NonEmpty Proposal)

planPosition :: Snapshot -> PositionTarget -> Either Rejection Plan
planQuotes   :: Snapshot -> QuoteIntent    -> Either Rejection Plan
```

Reject invalid input and request reconciliation for uncertain state. Return only `Keep` for unchanged orders. LiquidHaskell verification targets include positive quantities for new proposals and conservation of the total across partial fills. Planners return proposals. Separate boundaries handle reservations and transmission.
