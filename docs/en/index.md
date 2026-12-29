# QMTL design

A strategy author defines **what to observe and what outcome to seek** once. QMTL chooses where to compute, evaluates and runs strategies within their grants, and accounts for capital used and results earned together.

Design revision `v2.0` is the baseline. See the [Phase 2 decision record](design/README.md) for approved D1–D5 and [the choice of Haskell and LiquidHaskell](design/README.md#why-haskell-and-liquidhaskell). The Python and Rust SDKs support research and recording runs. Live orders are unsupported.

The [implementation roadmap](roadmap.md) links milestone goals to GitHub issues. To resume work, use the commands at the top of the [implementation and verification record](verification/progress.md) to compare the two branches, issues and merge history. [Implementation coverage](architecture/implementation_traceability.md) lists the scope tested for each rule and when further evidence is needed.

## What do you want to check?

| Question | Start here |
| --- | --- |
| How do I install QMTL and reopen an interrupted run? | [Installation and execution](getting_started.md) · [Reopen the original run](verification/run_reference.md) |
| How do I tell the first attempt from the first valid decision? | [Run summary and receipt times](verification/summary_observations.md) · [Input and command holds](verification/first_result.md) |
| Why is the net still unconfirmed when a run has finished? | [Fills and reconciliation across two slots](verification/recording_summary.md) |
| How do I author and edit the same strategy in Python or Rust? | [Author and submit](contracts/strategy_authoring.md) · [Runnable guide](verification/authoring_guide.md) · [World review and recovery](verification/market_review.md) |
| What changed first after I edited a strategy? | [Compare decisions and commands](verification/trace_comparison.md) · [First state difference and versions](verification/comparison_state.md) · [Original rows for each run](verification/run_rows.md) |
| What was tested from evaluation through capital reconciliation? | [Product review](verification/product.md) · [Training and decisions](verification/forecast.md) · [B1 approval and reconciliation](verification/campaign.md) · [Account valuation after a stop](verification/consistency.md) |
| Which loads and failures caused missed deadlines? | [Execution trials](verification/replay.md) · [Dispatch latency](verification/dispatch.md) · [Public feeds](verification/receiver.md) |
| What evidence supports a change in receive or send paths? | [Network design](architecture/network.md) · [Technique overhead](verification/network_cost.md) · [Path comparisons](verification/network_measurements.md) · [Simulated sends and reservations](verification/send_paths.md) · [Channel decisions and measurement scope](verification/path_experiments.md) |

## Start with two DAG submissions

The [first-run design](contracts/first_run.md) publishes quotes, records them in QuestDB and uses TagQuery to compute across history and new quotes. [Both modes](architecture/architecture.md) use the same service path. Explicit subscription and automatic elimination of duplicate work are separate capabilities. The strategy example below adds decisions and account responsibilities.

## When one quote reaches two strategies

A world is the policy scope for evaluating strategies and allocating permissions and capital together. In world W, A manages a position and B maintains quotes. C replays an earlier data cutoff. Even if A and B calculate the spread once, each strategy remains accountable for its orders and capital. This is why a computation plan also needs a **submission and review lifecycle** and **world-wide ledger reconciliation**.

These identifiers illustrate a design review. A here extends the [minimal closed-bar strategy](architecture/sdk.md) with quotes and a shared history feature. A and B have completed evaluation and applied allocation `L3` and activation `V7`. Follow a new B buy across two runs with the same quote.

| Owner and evidence | Normal path | A delayed bar coincides with revocation |
| --- | --- | --- |
| Observation boundary fixes quote `Q41` at 10:01:02 | The 10:01 bar has been applied. | The 10:01 bar arrives at 10:01:05. This example permits a prior bar up to 62 seconds old, so it uses 10:00. |
| Planner validates subgraph `G` and build `K` | Ask 9 and bid 4 yield 5 ticks for both. C has a different cutoff. | Quote-only G stays the same. Recompute features that depend on a different bar version. |
| Strategy decisions under placement `P2` | Compute spreads locally and share only a qualified common history feature. A emits a target and B emits quote intent `D41`. | Assume B reaches the same intent without the delayed bar. The [D3 default](architecture/time.md) returns unavailable and blocks a new order for this decision. |
| Account reservation `R8` and final send check | B has a valid grant and reservation. Send command `O8`. | The executor applies B’s revocation `V8` just after reservation. Block the send and release with evidence of non-dispatch. A retains its grant. |
| Fill `F8` and ledger `J9` | Apply only the notified fill once and attribute costs to B. | O8 creates no new fill. Late fills on earlier orders keep their original attribution. |

Join the records by run ID. The first divergence is an input version. In this example, applying revocation determines the send outcome. Keep estimated missed opportunities outside the accounts.

## Counterexamples to check in this scenario

- For pure computations finishing after the [Q41 cut](architecture/time.md), check lineage and deadlines. Late independent features, Q42 prices and fills are separate observations. [Stateful B1](architecture/sdk.md) also triggers decisions on fills and timers.
- The table shows **pre-dispatch** revocation. [Joint order revocation](architecture/execution.md) separately considers revoking B after sending 12 and filling 6. Use separate orders as the control and track [preservation of confirmed attribution](architecture/portfolio.md) and reservation release.
- [Pruning placements](architecture/placement.md) can miss a better combination. [Overall p99](verification/replay.md) can hide send latency. Distinguish [bounded checks](verification/assurance.md) from evidence gathered under actual load.

## Where each question is settled

| Order | Question | Authoritative documents |
| --- | --- | --- |
| 1. Product | What can I inspect after submission? | [First two DAGs](contracts/first_run.md) · [Strategy lifecycle and world approval](contracts/core_loop.md) |
| 2. Principles | Which responsibilities and boundaries persist? | [Design principles](architecture/design_principles.md) · [Capabilities and owners](architecture/architecture.md) |
| 3. Data | Was a value knowable and reusable then? | [Semantic types](architecture/semantic_types.md) · [Observation time](architecture/time.md) · [Identity and reuse](architecture/computation.md) |
| 4. Actions | Who decides and changes limits and orders? | [Decisions and proposals](architecture/decision_algebra.md) · [Authority and reservations](architecture/execution.md) · [Allocation and contribution](architecture/portfolio.md) |
| 5. Implementation | Where does a strategy written once run? | [Strategy authoring and submission](contracts/strategy_authoring.md) · [SDK and artifacts](architecture/sdk.md) · [Choosing local or shared computation](architecture/placement.md) |
| 6. Evidence | What drives adoption and support claims? | [Decisions and open questions](design/README.md) · [Specifications and proofs](verification/assurance.md) · [Replay and load trials](verification/replay.md) · [Measurements](verification/latency.md) |

Low-latency trials distinguish roughly 50ms Predict arrivals from simultaneous bursts. Follow [execution regions and waits](architecture/placement.md) → [recovery before dispatch and amendments](architecture/execution.md) → [action budgets and load trials](verification/replay.md) → [qualified scope](contracts/core_loop.md).
