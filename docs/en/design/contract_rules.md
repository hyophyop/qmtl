# Can the existing DAG interpret contracts and market rules?

[Review request #2274](https://github.com/hyophyop/qmtl/issues/2274) · [Baseline](https://github.com/hyophyop/qmtl/tree/837f0733922da2c165245ff1a52197b7cdeb2c90) · **Exploratory review complete, adoption deferred**

The same quote can imply different entitlements depending on when a contract was issued and how it settles. After a late correction, a reviewer needs both the original decision and an explanation of the revised interpretation. **Try option B first in an isolated experiment.** It lets a reviewer check rule selection separately from evaluation while retaining the observation order and account owner. Cost and preservation of meaning remain unverified.

This review leaves the [v2.0 decisions](README.md) and [#2121](https://github.com/hyophyop/qmtl/issues/2121) intact. Types and examples below are proposals. Adoption, product implementation, milestone assignment, approval of regulatory interpretations, actual payments or orders, and changes to World authority are outside this review.

## Three alternatives against the same criteria

| Criterion | A · General DAG nodes | B · Separate rule representation with the existing DAG | C · External evaluator |
| --- | --- | --- | --- |
| Sources and correction impact | A reviewer must recover provenance and revisions for each operator. | Trace a clause and selection evidence down to consumers. | The publisher must supply evidence and earlier revisions. |
| Time and replay | Reuse input order. Nodes must have no internal access to the latest rule. | Freeze the observation boundary, then pass only selected rules to a pure function. | Replay must recover external calculation time as well as QMTL receipt and application order. |
| Haskell and verification | Easy to write one reference payoff function. Shared meaning needs repeated checks. | Sum types separate refusal and success. One interpreter covers multiple clauses. The translation must be verified. | An independent interpreter is possible. Tests must also cover serialization and agreement between implementations. |
| Execution and failure | No new transport. Strategies may inherit rule-specific failure handling. | Separate static review before approval from input-specific interpretation. Define the supported fragment. | Deploy independently. Handle an extra boundary for delay, outages, duplicates and correction handoff. |
| Decision | Keep a single fixed formula as a control. Reject as the general solution. | Test on a small example. Defer production adoption. | Defer until a case requires independent external ownership of rules. |

## Boundaries and gaps by specification

| Existing source and identifiers | Responsibility to reuse | Gap or conflict |
| --- | --- | --- |
| [Design decisions](README.md) D1–D5 | Preserve meaning and submission across both modes. | Rule authorship and review of source interpretation need owners. |
| [Semantic types](../architecture/semantic_types.md) `SEM-CAUSAL-STREAM`, `SEM-DELAYED-STREAM`, `SEM-IMMUTABLE-ARTIFACT` | Distinguish applied facts, delayed corrections and frozen bundles. | Payoffs, observed prices, reporting fields and eligibility need distinct types. |
| [Time](../architecture/time.md) `TIME-OBSERVATION` | Preserve source boundaries, receipt and application order. | Legal or contractual effective dates alone cannot establish availability at a decision. |
| [Computation identity](../architecture/computation.md) `GRAPH-REUSE` | Separate logical operation, graph, build, execution lineage and mutable state. | Two cohorts using the same formula must keep their execution results separate. |
| [Decision algebra](../architecture/decision_algebra.md) `DEC-SCORE`, `PLAN-POSITION-PLANNER` | Strategies read evidence and make their own decisions. | A candidate relationship conveys no order intent or send authority. |
| [Placement](../architecture/placement.md) `PLAN-COMPUTE-PLACEMENT` | Recheck each consumer's inputs, authority, deadline and generation handoff. | Keep document parsing, proofs and relationship search off the order path. Assume no remote placement. |
| [Execution authority](../architecture/execution.md) `EXEC-RESERVATION`, [mutable state](../architecture/semantic_types.md) `SEM-MUTABLE-EXECUTION-STATE`, `SEM-COMMAND-VALUE` | The account owns reservation, submission, fills, cancellation and settlement. | Adding a scheduled payment to cash or order authority would double count it. |
| [World allocation](../architecture/portfolio.md) `CTRL-WORLD-ALLOCATION-TWO-STEP`, `CTRL-REBALANCING-SCHEMA-HANDSHAKE`, `PORTFOLIO-CONTRIBUTION` | Separate plan review, approval, application, reconciliation and exclusion replay. | A reviewer must recheck dependent evidence when a premise changes. Only ledger events correct confirmed attribution. |

## Proposed inputs and transitions

**From source to value.** Retain the original document, clause location, issuer, revision and content fingerprint. Key a rule by jurisdiction, venue, product, the cohort of eligible contracts, kind of rule, rule ID and revision. Each immutable revision points to the superseded or corrected clause and justification. A fact key needs provider, subject, unit, observation interval, sequence and revision. Record source, receipt, verification and application times separately.

1. At ingestion validate units, currency, sign, precision, rounding point, time zone, calendar, effective interval `[start, end)` and subject. Withhold ambiguous clauses and unsupported operations. The amount 0 is distinct from a missing value.
2. Select applicable subjects. Consider only revisions announced, received, verified and applied within the frozen observation boundary. Use per-source application sequence to break time ties. Corrections apply only to named clauses and retroactive intervals. Respect prospective effective dates and keep earlier cohorts under grandfathering provisions. Quarantine ambiguous precedence, cycles, conflicts and unconfirmed facts with evidence. Resolve precedence using explicit source rankings and revision relationships. Arrival order grants no priority.
3. A declarative intermediate representation (IR) covers conditions, quantities, unit conversion, payoffs, costs, rights, obligations and transitions on events. Route reporting rules to a separate output. Given the selected bundle, prior state, external facts and event, the interpreter returns the next state, scheduled cash flows and evidence, or a reason to withhold. For example, once a price has crossed a barrier, that state survives a price reversal. A missing event or prior state cannot establish that no crossing occurred.
4. The owner of each contract history checks the prior state revision and event key before recording the transition once. Recompute restatements in a separate history. The function cannot mutate the QMTL ledger or World approvals. A result supplied by another service becomes available only upon application after arrival.

**Candidate types.** A query is one of `Actual cut`, `Restated target asOf` or `Hypothetical base scenario`. Public constructors validate the required times and scenarios. Selection returns either `Selected bundle evidence` or `Quarantined reasons` with at least one reason. Bind currency and unit to amounts, and cohort and application position to quotes. Interpretation accepts only inputs with matching, validated cohort and units. A payoff transition yields either `Advanced state flows evidence` or `Withheld reasons`. Reporting fields and eligibility have no conversion to cash flows. Only actual-at-cut results can enter the existing observation procedure.

**Perspective and reuse.** Actual-at-cut replay freezes the original observation vector and selection. Restatement specifies a later evidence boundary for the same target time. A counterfactual must carry an original reference, assumption ID and explicit overrides. Restatements and counterfactuals cannot feed actual decisions.

When rules are typed inputs, reuse a graph only with identical operator semantics and numeric rules, normalized parameters, named ports, wiring, schema, temporal contract and required capabilities. Embedding a clause as a constant changes the parameters. A change of operator meaning starts with a new operator ID. Bind the execution result to build fingerprint, context, perspective, target and evidence times, cohort, rule bundle, revisions of observed facts and quotes, and prior state. Equal amounts cannot establish another consumer's read authority.

Record dependencies from source document to clause, applicable subjects and revision selection, interpretation, output port and review evidence. Include the revision of the applicable rule catalogue in selection. Following only the clauses chosen earlier would miss new retroactive clauses. Reconsider overlapping intervals, subjects and rule kinds first. Invalidate only evidence downstream of changed outputs. A reporting-only revision affects reporting evidence alone. Preserve earlier runs, ledgers and their original checks.

## Independent synthetic checks

Fix one fictional contract C1, payoffs and costs in one unit, and quote Q21 from the same cohort. Positions are synthetic sequence numbers independent of wall time. P1 sets a payoff of 110 by position 20. Assumed total cost is the quote of 100 plus a fee of 6. P2 retroactively corrects the payoff to 102 for an interval containing position 21. It is announced at 22, received at 23, verified at 24 and applied at 25. Reporting revision R2 replaces R1 at 26.

| Query | Evidence | Expected by hand |
| --- | --- | --- |
| Decision at 21 | C1, P1, Q21, R1 | 110 − (100 + 6) = +4 |
| Original replay of 21 after 25 | Evidence frozen at 21 | +4, original record intact |
| Restate 21 as of 24 | Before application of P2 | +4 |
| Restate 21 as of 25 | P2, Q21, R1 | 102 − 106 = −4, separate result |
| Restate 21 as of 26 | P2, Q21, R2 | −4, only the report changes |
| Counterfactual H1 at 21 | P1 with only the fee replaced by 8 | 110 − 108 = +2, attributed only to H1 |
| Amendment for new members only | Separate input with grandfathered C1 under P1 | +4, separate from the new cohort |
| Quote from a different cohort, wrong unit, missing application time, conflicting highest-ranked clauses | Change one premise at a time. | Quarantine each case, no amount or order |

A separate state control starts uncrossed with a barrier at or above 10. Prices of 9, 10 and 8 in order give uncrossed, crossed and crossed. Repeating the event key at 10 adds no transition. If the position for 10 is missing, 8 alone cannot determine the state.

The differences check the sign under a rule change. They provide no estimate of observed prices, fill probability or market returns. This table defines independent expectations. There are no execution results yet.

## Prior work and trust boundaries

- [Annenkov and Elsman's certified compilation](https://arxiv.org/abs/2108.03076) provides a precedent for verification from declarative contracts to payoff expressions and extraction to Haskell. [Coq/Rocq](https://rocq-prover.org/doc/V9.0.0/refman/) or [Lean](https://lean-lang.org/doc/reference/latest/Elaboration-and-Compilation/) could express preservation for each operation in a small language and check proof terms. Check formal premises, extraction, build correspondence with deployed artifacts and hardware separately. One proof assistant would suffice.
- Use the before and after states and primitive events of [FINOS CDM](https://cdm.finos.org/docs/event-model/) as candidates for lifecycle mapping. Consider the separation of contract types and risk factors in [ACTUS](https://www.actusfrf.org/methodology) for cash flow controls. Market-specific eligibility and precedence of retroactive corrections need explicit specifications.
- Review clause-to-field mapping using functional reporting rules in [Rune](https://rune.finos.org/docs/modelling-components/reporting/) and the reporting path in [ISDA DRR](https://drr-docs.isda.org/docs/using-drr/implement-drr/). Assume no guarantees of source interpretation, legal completeness or applicability across jurisdictions.
- Try [LiquidHaskell](https://ucsd-progsys.github.io/liquidhaskell-tutorial/) for range and ordering conditions in core functions and [SMT](https://microsoft.github.io/z3guide/docs/logic/intro/) for examples of overlapping conditions. Treat timeouts and unknown outcomes as unverified. Use [linear programming](https://docs.mosek.com/modeling-cookbook/linear.html) to propose relationships within assumed linear constraints only. Check solutions and bounds with independent arithmetic and reevaluate rounding and nonlinear conditions under the original rules. Search results convey no execution rights.

## Verification plan and follow-up decisions

Separate [specification-driven development (SDD) and proof-driven development (PDD)](../verification/assurance.md) by claim.

| Claim | Independent evidence | Example failure |
| --- | --- | --- |
| Source and types express the intended values. | Review of each clause, unit, cohort and boundary checks, the table above and a separately authored impact list | A report correction changes a payoff or P2 enters the decision at 21. |
| Translation preserves meaning. | Specify equality of values, states and withholding reasons between interpretation and translation for all supported expressions. Prove initial state and single-step preservation separately. | Negative rounding, a boundary date or a state after a barrier crossing differs. |
| Execution trace and ledger reconcile. | Fix the build and inputs, compare sequence, first divergence, duplicates, restart and account transitions across both modes. | A restatement changes prior ledger entries or approval scope. |
| Pricing assumptions remain visible. | Freeze observations, assumptions, risk factor scenarios, costs and valuation time separately. | One path's difference is presented as an actual return or unconditional relationship. |

**Minimum experiment before a decision.** Work through C1 and a single barrier crossing independently, then compare A's direct function with B's small pure interpreter. Inject one correction, reversal of order, omission and reporting change at a time. Require agreement on the table, transitions, first refusal reason and impact list. An unrelated reporting change must preserve economic calculations. Defer adoption if any difference remains unexplained. This experiment alone cannot establish correctness of the full compiler.

**Two proposed follow-up issues.** Independent expectations for selection and correction can be authored without an evaluator. Comparing the small interpreter with the DAG requires the frozen inputs and expectations of the first proposal. Reporting standard mapping and pricing research are independent of both. Revision approval ownership, precedence of sources in a conflict, supported events and arithmetic, external data rights and history retention remain undecided.

If adopted, consider `CONTRACT-RULE-SELECTION` for cohort and revision selection and `SEM-CONTRACT-PAYOFF` for interpretation and state transitions in both languages. Link the existing time, computation and authority specifications to the relevant rules. Only after approval of independent inputs and expectations should both [traceability tables](../architecture/implementation_traceability.md) map implementation and tests. This proposal adds nothing to the current classification of 42 findings.
