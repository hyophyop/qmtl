# Verifying specification changes and pure rules

Review three questions separately when the design changes. Is the requirement sufficient? Does the target function satisfy it? Does the execution path provide the same inputs and state? The first subject is closed-bar selection under the [time contract](../architecture/time.md). The bounded fill allocation check below is recorded separately. The [core verification record](progress.md) separates proofs on actual functions from execution tests.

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

## Haskell · Rust · Elixir · Roc

The [core language decision](../design/README.md#why-haskell-and-liquidhaskell) asks **which faulty implementations fail under an unchanged public signature**. On 2026-12-14 we checked isolated examples on macOS arm64 with GHC 9.14.1, rustc 1.100.1, Elixir 1.20.5 (OTP 28) and Roc 0.1.0. Rust forbade `unsafe`. Elixir retained `@spec` and guards. Roc used `roc build` for effects and branching and `roc check` for grants, arithmetic and aborts.

### Changes rejected by default

All four accepted the control using only explicit inputs. Rejection required both the expected diagnostic and a failing exit status. Acceptance means the example passed compilation or static checking.

| Mutation | Haskell | Rust | Elixir | Roc |
| --- | --- | --- | --- | --- |
| Read the clock directly inside a decision | Rejected | Accepted | Accepted | Rejected |
| Read an environment variable inside a decision | Rejected | Accepted | Accepted | Rejected |
| Add revocation and omit its explicit branch | Accepted | Rejected | Accepted | Rejected |
| Pass one grant value to two commands | Accepted | Rejected | Accepted | Accepted |
| Compute remaining capacity as `cap − used + 1` | Accepted | Accepted | Accepted | Accepted |
| Abort explicitly on some inputs | Accepted | Accepted | Accepted | Accepted |

- **Replay** — GHC rejected `IO Plan` where the signature required `Plan`. [Roc](https://www.roc-lang.org/functional) rejected an effectful `Bool => Plan` where it required a pure `Bool -> Plan`. In Rust and Elixir, changing only the environment variable `QMTL_PROBE` from 0 to 1 changed the same `decide(true)` call from hold to submit. The programs printed decisions and sent no orders.
- **Revocation** — [Rust enums](https://doc.rust-lang.org/error_codes/E0004.html) and [closed Roc event types](https://www.roc-lang.org/docs/stable/langref/pattern-matching/) caught the omission. [Elixir](https://hexdocs.pm/elixir/1.20.5/gradual-set-theoretic-types.html) accepted it even with all three events in a guard and `--warnings-as-errors`. Passing `:revoke` raised `CaseClauseError`.
- **Deployment** — All three failed Roc builds returned exit code 1 and left executables. The binary missing the revocation branch succeeded on an ordinary event and crashed on revocation. Given [how Roc executes code with errors](https://www.roc-lang.org/docs/stable/langref/compile-time/), require build success before accepting an artifact.
- **Grants** — Rust rejected the [second move](https://doc.rust-lang.org/error_codes/E0382.html) of a value with neither `Copy` nor `Clone`. This check does not cover reissuing grants or duplicate dispatch after restart.

### What build settings and type design added

Default GHC allowed a bypass through `unsafePerformIO`. [Safe Haskell](https://downloads.haskell.org/ghc/9.14.1/docs/users_guide/exts/safe_haskell.html) with `-XSafe` rejected the direct import of `System.IO.Unsafe`. The flag `-Werror=incomplete-patterns` rejected the missing revocation branch. A [linear argument](https://downloads.haskell.org/ghc/9.14.1/docs/users_guide/exts/linear_types.html) `%1 ->` rejected duplicate grant use. Identify trusted modules and dependencies and test transitions for catch-all branches that mishandle revocation.

With identical five-tick spreads for [Q41 and Q42](../architecture/time.md), three markers represented the origins of the observation, derived value and inventory. We compared a valid same-cut combination with a Q42 decision using a Q41 derivation, checking whether `[42, 41, 42]` was possible.

| Language | What allowed mixing | What stopped mixing |
| --- | --- | --- |
| Haskell | Plain records. An earlier GHC 9.4.8 experiment also permitted mixing through `coerce` with the inferred role. | [Fresh type scopes per cut and hidden constructors](../architecture/semantic_types.md) rejected direct mixing. A `nominal` [role](https://downloads.haskell.org/ghc/9.14.1/docs/users_guide/exts/roles.html) also blocked `coerce`. |
| Rust | A covariant marker allowed mixing even with scopes introduced by `for<'c> FnOnce(Cut<'c>) -> R`. | An [invariant marker](https://doc.rust-lang.org/reference/subtyping.html) `PhantomData<fn(&'c ()) -> &'c ()>` rejected it. |
| Elixir | Records with the same structure accepted different IDs. | A pattern requiring all three IDs to match rejected mixed inputs at runtime. |
| Roc | Both runtime IDs had type `U64` even in an opaque `View(c)`. | Two distinct predeclared types caught mixing statically. Explicit comparison of dynamic IDs returned `Err(MixedCut)`. |

[Roc's type system](https://www.roc-lang.org/docs/stable/langref/types/) excludes higher-rank types, so the Haskell pattern accepting a callback polymorphic in `forall c` cannot transfer directly. In every language, validate the input fingerprint, port and build before tying a shared result from another process to a cut.

### What LiquidHaskell caught

Both implementations passed GHC. We applied the same [LiquidHaskell](https://github.com/ucsd-progsys/liquidhaskell) specification to both. For `0 ≤ used ≤ cap`, remaining capacity must be nonnegative and sum with usage to the limit.

```haskell
{-@ remaining :: cap:Int -> used:{v:Int | 0 <= v && v <= cap}
              -> {n:Int | n + used == cap && 0 <= n} @-}
remaining :: Int -> Int -> Int
remaining cap used = cap - used
```

With LiquidHaskell 0.9.14.1.2 and Z3 5.5.0 this function was `SAFE`. Changing only the final expression to `cap - used + 1` produced `UNSAFE`. For example, at a limit and usage of five the faulty implementation reports one unit left. We ran the plugin separately from Safe Haskell. The result covers only this function under its preconditions.

**Proposed core check** — For each new pure transition, accept the valid implementation and fail the build separately for an injected external read and a missing explicit event case. Check [SDK effect declarations and input records](../architecture/sdk.md) separately. M1 checks the actual core build and eligibility and maximum functions for closed bars. Ledger and load checks require separate evidence.

## Properties for proof-driven development

The first core target for proof-driven development (PDD) is a pure function that takes explicit observation history and decision criteria and returns a bar or a reason for unavailability.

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
