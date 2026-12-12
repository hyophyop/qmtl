---
spec_version: v2.0-draft
---

# Value semantics and legal connections

The integer 5 could represent a five-tick spread, five units remaining on an order or a future return of 5%. Before connecting strategy ports, establish **what a value represents, when it is knowable, who may read or change it and which actions it may inform**.

## When can a value be used?

### Observations at decision time

Concept ID: `SEM-CAUSAL-STREAM`

Under the [time contract](time.md), bind each fixed quote, inventory view and external feature to its source position and revision. An independent external feature must already be observed. A spread derived from a frozen quote can finish later. Establish the same input scope and pure operation regardless of placement. Never substitute zero or an empty order set for a required missing input.

### Values resolved later

Concept ID: `SEM-DELAYED-STREAM`

Whether an order filled after a decision or the return five seconds later can serve as a training or evaluation label for that decision. Aggregation, conversion and storage preserve this dependency. Reject connections that feed the label back into a feature at the original decision.

A later fill notice can become a new observation for decisions after its receipt and application. Record the purpose and reference time to distinguish it from a label assigned to a past decision using the same fill.

## Who owns a value?

### Immutable artifacts

Concept ID: `SEM-IMMUTABLE-ARTIFACT`

Bind dataset snapshots, features and trained models to a content fingerprint and production lineage. Corrections create a new version. Read-only access alone is insufficient for use at a given decision. For example, check when the last training input became available, when the model was ready and which version the evaluation allowed. [Computation reuse](computation.md) defines the conditions for reading results from another context.

### Mutable execution state

Concept ID: `SEM-MUTABLE-EXECUTION-STATE`

The respective [state owners](execution.md) update account limits and remaining order quantities. Strategies receive versioned snapshots within their read scope. A and B can consume a common feature without gaining permission to update each other’s reservations. C can change only isolated state during historical replay.

## Which actions are allowed?

### Decision values

Concept ID: `SEM-DECISION-VALUE`

A strategy derives [scores, targets and intents](decision_algebra.md) from eligible observations and explicit policy inputs. Bind the result to the strategy version and decision position. The planner can propose changes from this value. That step grants no authority to update the ledger or transmit externally.

### Commands eligible for transmission

Concept ID: `SEM-COMMAND-VALUE`

Only the executor can construct a sendable command after checking action-specific authority and state. External responses and fills pass through the observation boundary again. Reject any connection that treats commanded quantity as filled quantity.

## Implementation boundary and verification examples

The [Python and Rust SDKs](sdk.md) declare port types, units, timing rules, ownership scope and effects. The Haskell core validates declarations before constructing internal types. These signatures illustrate the provisional design.

```haskell
observe :: Cut c -> History a -> Either Unavailable (Observed c a)
spread  :: Observed c Quote -> Derived c Spread
decide  :: Policy c -> Derived c Spread -> InventoryView c -> Decision c
```

`c` is a type marker for one cut. Keep constructors private and combine observations, derived values and inventory views carrying that same marker. Results crossing a process boundary must regain the marker through input fingerprint, port and build validation. LiquidHaskell candidates include proving that successful observations lie within the cut and derivations use only that scope. Check completion and deadlines against execution records.

Give the marker `c` a fresh scope for each input cut. For example, use `withCut :: VerifiedInputs -> (forall c. Cut c -> r) -> r` and declare the marker role `nominal` on each exposed type. Check source eligibility and [order and ledger consistency](execution.md) before assigning the same marker. [Compilation counterexamples](../verification/assurance.md) separate responsibilities of the boundary from those of its consumers.

| Checkpoint | Case | Outcome |
| --- | --- | --- |
| Submission | Convert a future label to a number and connect it to live inference | Reject with the label source and first offending port |
| Submission | Declare a sendable command as a strategy output | Reject unauthorized construction |
| Input freeze | An external feature is first applied after the Q41 cut | Unavailable for this decision |
| Computation | Derive the spread from the same observation after the Q41 cut | Allow an on-time decision. Reject substitution of a Q42 result. |
| Dispatch | Revocation applied after the decision | Retain the decision value and refuse construction of a sendable command. |
