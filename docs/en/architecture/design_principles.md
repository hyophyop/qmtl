---
spec_version: v2.0
---

# Design principles

Authors should be able to explain the same decision across changes to placement, language and execution environment. Apply these principles when assigning or changing [capabilities and state owners](architecture.md). The [decision record](../design/README.md) distinguishes specific choices and their scope.

## Preserve strategy meaning

| Principle | Review question |
| --- | --- |
| Capability first · Concept ID: `PRIN-CAPABILITY-FIRST` | Can authors declare observation, computation and execution needs without naming a process? |
| Composition over exceptions · Concept ID: `PRIN-COMPOSITION-OVER-EXCEPTIONS` | Can consumers of every quote and consumers of bars compose their own time contracts over the same data? |
| Semantic constraints · Concept ID: `PRIN-SEMANTIC-CONSTRAINTS` | Do boundaries reject future labels, incompatible units and unauthorized state even when ports share a numeric type? |
| Core neutrality · Concept ID: `PRIN-CORE-NEUTRALITY` | Do reusable operations retain their meaning across venue conversions and strategy-specific trading rules? |

## Assign responsibilities before composition

| Principle | Review question |
| --- | --- |
| Language enforcement · Concept ID: `PRIN-LANGUAGE-GUARANTEES` | Which invalid changes to an implementation fail by default under an unchanged public type? Are the roles of [type design, extra settings, proofs and runtime checks](../verification/assurance.md#haskell-rust-elixir-roc) explicit? |
| Explicit boundaries · Concept ID: `PRIN-EXPLICIT-BOUNDARIES` | Can a decision be replayed with explicit time, inputs and state? Who handles effects and failures? |
| Extensions add contracts · Concept ID: `PRIN-EXTENSION-ADDS-CONTRACTS` | Does a new operation or market specify support, rejection reasons, versions and independent expectations? |
| Profiles are examples · Concept ID: `PRIN-PROFILES-ARE-EXAMPLES` | Could illustrative numbers or results under a particular load be mistaken for defaults or universal guarantees? |
| Responsibility first · Concept ID: `PRIN-RESPONSIBILITY-BEFORE-COMPOSITION` | After merging or splitting computation, is it unambiguous who may publish, reserve and send? |

For example, review a shared feature against [reuse eligibility](computation.md), [per-consumer costs and deadlines](placement.md) and [order state and authority](execution.md). Even an eligible, cheaper shared plan fails if it loses a strategy’s individual rejection reasons.
