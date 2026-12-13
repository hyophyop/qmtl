# Verifying specification changes and pure rules

Review three questions separately when the design changes. Is the requirement sufficient? Does the target function satisfy it? Does the execution path provide the same inputs and state? The first subject is closed-bar selection under the [time contract](../architecture/time.md). The bounded fill allocation check below is recorded separately. Implementation equivalence, performance and formal proofs remain unverified.

## Connecting evidence for one rule

Follow `SEM-CAUSAL-STREAM` and `TIME-OBSERVATION` in the [traceability register](../architecture/implementation_traceability.md). Link the following evidence to each rule revision. Evidence that has yet to be rechecked remains attached to its original revision.

| Evidence | Record | Review question |
| --- | --- | --- |
| Proposal and decision | Rationale, previous and revised conditions, scope, open points and approval history | Which inputs should lead to a different decision? |
| Independent expectations | Input order, initial state, expected selection, readiness, rejection reason and rationale | Do the cases distinguish valid inputs from forbidden ones? |
| Formal specification | Preconditions, postconditions, counterexamples and excluded boundaries | Can a valid input satisfy the preconditions and yield the required result? |
| Implementation and checks | Function and build identifiers, tools and versions, invocation, assumptions and results | Was the rule checked against the function used by the execution plan? |
| Execution trace | Input fingerprint, plan, first divergence or range of agreement | Does the behavior survive transformation, placement and delivery? |

Derive and freeze expectations from the contract before inspecting implementation output. Keep separate expectations for unresolved alternatives and exclude them from passing cases until a decision is made.

A counterexample explanation tool shows the first divergent row under the same application order. For an implementation releasing a reservation on cancel request, display prior reservation 4, expected 4, observed 0, the incorrectly allowed replacement of 5 and `EXEC-RESERVATION`. Distinguish raw records, assumptions and untested intervals. The tool has no authority to approve or edit the specification.

## Measuring the impact of a specification change

Use a **hypothetical change** that toggles acceptance of a bar exactly at the age limit. Keep the current verification baseline intact.

1. An independent reviewer lists the items to revisit in advance. Include input timing, selection logic, refinement conditions, SDK boundary cases, replay expectations and conditions for reusing the result. Include unrelated rules as controls.
2. With the same materials and time budget, compare following document and file links alone with following the evidence for each rule. Use a common unit of review to count omissions and unnecessary reviews and record elapsed time.
3. Apply the same sequence to the original and revised specifications, model and implementation. Check both the intended change at the boundary and unchanged results elsewhere. Separately reproduce one resolved discrepancy before and after its fix to check whether the process identifies the cause.

This experiment measures how well specification-driven development (SDD) identifies the impact of a change. Test pass rates across languages belong to the experiment below.

## Changes rejected by the language by default

Evaluate the [language decision](../design/README.md) by **which invalid changes the compiler rejects under an unchanged public signature**. Replaying observations requires decisions to have no hidden dependency on the clock or environment. Ordinary Haskell effects expose `IO` in the type. Read time and external values at the boundary, record application order and pass them to the [pure transition](../architecture/architecture.md).

Compare default GHC 9.4.8, GHC with `-XSafe` and `-Werror=incomplete-patterns`, and rustc 1.91.1 with `unsafe` forbidden. All three accepted the control using only explicit inputs. For rejections, compare the intended type or pattern diagnostic and exclude unrelated build failures.

| Mutation | Observed default behavior | Extra condition or remaining check |
| --- | --- | --- |
| Read clock or environment inside `Bool -> Plan` or `fn(bool) -> Plan` to change the decision | GHC rejected `IO Plan` where the signature required `Plan`. Rust allowed both changes. | Default GHC allowed a bypass via `unsafePerformIO`. [Safe Haskell](https://downloads.haskell.org/ghc/9.4.8/docs/users_guide/exts/safe_haskell.html) rejected that direct import. Identify trusted modules and dependencies. |
| Add revocation to an event type and omit it from explicit cases | GHC accepted it. Rust's [enum match check](https://doc.rust-lang.org/error_codes/E0004.html) rejected it. | GHC rejected it with `-Werror=incomplete-patterns`. Test transitions when a catch-all branch could mishandle the event. |
| Put one grant value into two commands | Ordinary Haskell parameters allowed it. Rust rejected a [second move](https://doc.rust-lang.org/error_codes/E0382.html) of a non-copyable value. | GHC rejected duplicate use of a [linear argument](https://downloads.haskell.org/ghc/9.4.8/docs/users_guide/exts/linear_types.html) `%1 ->`. Test duplicate dispatch across restarts separately. |
| Compute remaining capacity as `cap − used + 1` or abort on some inputs | Both languages allowed plain integer arithmetic and explicit aborts. | Check arithmetic relations and outcomes for all valid inputs. [LiquidHaskell](https://github.com/ucsd-progsys/liquidhaskell) needs specifications and evidence that its plugin ran. |

Assess the [cut marker](../architecture/semantic_types.md) as a separate type design choice. With hidden constructors and distinct scopes per cut, GHC rejected direct mixing of a Q41 derivation into Q42. Mixing via `coerce` succeeded with the inferred role and failed after setting the [role](https://downloads.haskell.org/ghc/9.4.8/docs/users_guide/exts/roles.html) to `nominal`. In Rust, introducing scopes with `for<'c> FnOnce(Cut<'c>) -> R` still allowed mixing with a covariant marker. The [invariant marker](https://doc.rust-lang.org/reference/subtyping.html) `PhantomData<fn(&'c ()) -> &'c ()>` rejected it. Valid same-cut combinations passed in both languages.

The proposed core build should fail if a pure decision directly reads an external value or omits an explicit event case. For each new state transition, check a valid implementation and both faulty variants. For user operations crossing language boundaries, separately check [SDK effect declarations and input records](../architecture/sdk.md).

For the actual core, separate compiler defaults, type design, selected build restrictions, refinement proofs and runtime trials. These examples cannot establish delivery of a core build, external input validation, proofs or live behavior.

## Properties for proof-driven development

Haskell is the provisional implementation language and LiquidHaskell the primary verification tool. The first unit for proof-driven development (PDD) is a pure function that takes explicit observation history and decision criteria and returns a bar or a reason for unavailability.

- **Selection safety** — Under the [D3](../architecture/time.md) default, the bar must close at the required calendar boundary. With fallback enabled, the latest eligible bar must meet the declared inclusive age bound. Receipt, application and finality must be established within the frozen inputs in both cases.
- **Selection completeness** — If a candidate is eligible and all other requirements hold, the function must return one. An unavailable result needs evidence for the stated failure condition.
- **Preservation of earlier decisions** — For identical applied histories up to a decision, check that appending later arrivals preserves the original result and reason. If constructing the history falls outside the proof, check the property during [integrated replay](replay.md) as well.

If a proof takes an already ordered candidate list as input, record assumptions about ordering, omissions and clock conversions separately. Identify who checks each assumption and the consequences of unchecked assumptions. External message accuracy, deployment latency and recovery need separate verification.

## Bounds of the fill attribution check

Review `CTRL-REBALANCING-SCHEMA-HANDSHAKE` in the [attribution rule](../architecture/portfolio.md) together with `EXEC-RESERVATION` in [execution state](../architecture/execution.md). The following results come from independently evaluating the documented quantity rules.

| Scope | Reproduction | Result |
| --- | --- | --- |
| Request vectors | Enumerate all ordered vectors for 1…4 strategies requesting 1…4 lots each. Break ties in vector order. | 340 vectors |
| Rejected rounding | Increase cumulative fills one lot at a time from 0 through total request size and compare to prior attribution. | 242 transitions decreased at least one allocation, including 2 → 3 for `(2, 1, 2)`. |
| Proposed fixed sequence | For total `N` and every `0 ≤ f < g ≤ N` compare prior counts plus the added segment with a direct count of the first `g` entries. | 17,160 transitions with zero decreases, cap violations or incorrect increment sums |
| Split notices | For each `g = 1…N` split or join each of the `g − 1` gaps between units. Accumulate each of the `2^(g−1)` partitions and compare with a single notice. | 837,590 cases with zero final quantity differences |

The enumeration covers ordinary fills, fixed rules and zero unallocated quantity. Duplicate IDs should add zero, late fills during revocation follow the original sequence and corrections require separate postings. These cases, gaps, conflicts and restarts still require actual ledger replay. The table establishes no price or fee fairness or operational performance.

The proposed LiquidHaskell checks on the actual transition assume valid requests, a fixed sequence and a reconciled fill range. Check `oldᵢ ≤ newᵢ ≤ qᵢ` and `Σ(newᵢ − oldᵢ) = g − f`. Separately verify that the generator emits exactly the requested units and that split application equals a single application.

## Isolating the added value of each check

Use the same inputs, expectations, mutations and time budget. Run property tests in Python and Haskell separately. Measure a further arm that **adds LiquidHaskell checks to the same Haskell function and property tests**. If the function also changes, report language, implementation and verification method as jointly varying.

| Fixed | Changed | How to expose false acceptance |
| --- | --- | --- |
| Implementation and independent expectations | Specification without freshness | Find an expired bar that becomes admissible and check it against the original expectation. |
| Valid input examples | Preconditions admitting no valid input | Directly check that the valid examples satisfy the preconditions. |
| Approved specification | Function that selects a future bar or always returns unavailable | Include both a later-arrival extension and a positive selection case. |
| Event sequence and application order | Transition model or execution plan | Record the first diverging input, prior state, result and rule in the model and execution traces. |

When using sequences generated by Quint, retain the mapping to actual function inputs. A model with no implementation link can supply candidate counterexamples.

Separate first attempts from results after correction. For each method report valid fault mutations, detections, misses, inconclusive cases and false rejections of valid cases. Treat timeouts and tool failures as inconclusive. Use setup, specification, checking and repair time alongside additional errors found to decide whether to expand, retain or narrow proof coverage.
