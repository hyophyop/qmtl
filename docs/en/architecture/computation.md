---
spec_version: v2.0
---

# Computation identity and reuse eligibility

Concept ID: `GRAPH-REUSE`

When two strategies request the same value, can each use a single result as if it had computed that value independently?
The graph identifies common operations. **Each consumer's inputs and permissions determine eligibility.**
[Placement](placement.md) decides where to run eligible computations.

## Five kinds of identity

In world W, strategies A and B read the same quotes and compute the spread. Strategy C replays data up to an earlier cutoff.
A and B can share a subgraph even when their subsequent order intents differ.

| Identity | Required information | Example |
| --- | --- | --- |
| Logical operation ID | Operation name and semantic version, input and output types and units, numeric rules | Integer subtraction in ticks, version 1 |
| Logical graph ID | Operation IDs, normalized parameters, named port bindings, schema and time contracts, required capabilities | Subgraph G with `lhs ← ask` and `rhs ← bid` |
| Executable artifact ID | Code and dependencies, build settings, executable content digest | Build K that executes G |
| Execution and cache key | Subgraph, artifact, execution context and resolved input lineage. Include observation range and input versions for an individual result | Result of G from K in W through quote 41 |
| Mutable state ID | State kind, authoritative ownership scope and resource identifier. Check ownership generation and state version on mutation | The account limit in W and strategy A's order slot are distinct states |

With `ask = 9` and `bid = 4`, reversing the order of connection records preserves the result 5.
Swapping the port bindings yields −5 and changes the graph ID. Reject submissions that bind one named input twice.
Subscribing to a result conveys no trading capacity or policy approval.

## Reuse eligibility

The planner identifies pure subgraphs that may be shared. The runtime checks each consumer at subscription and again at delivery.
Withhold reuse and record the reason if any condition cannot be verified. Independent computation also checks input legality and [observation time](time.md).

| Dimension | Match or condition for eligibility | Difference or missing evidence |
| --- | --- | --- |
| Operation and graph | Matching port semantics, units, parameters, time rules and input interpretation | Replan affected operations and dependent computations |
| Artifact | Matching actual build digest | Reject execution cache reuse across builds |
| World and execution domain | Both scopes match and the consumer has read access | Isolate execution caches |
| Dataset cutoff and partition | Identical dataset version and query scope | Compute separately for a different cutoff as in strategy C |
| Input lineage | Matching resolved input sets, schemas, revisions, observation order and required windows | Recompute from the first affected result |
| Mutable state and external effects | Use an authorized immutable snapshot with its version as an explicit input | Exclude the state itself, reservation changes and authority to send |

A transferable **immutable artifact** can enter another domain as a new input after checking separate read authority, content digest, production lineage and temporal eligibility.
For example, a feature revised after market close is ineligible when reproducing a morning decision.

When several consumers use a [registered calculation in a strategy](sdk.md) during one event, keep the original observation and private state scope. Do not carry call results across events.

## Selecting published inputs with TagQuery

Concept ID: `GRAPH-TAGQUERY`

Discovery and subscription for source streams and explicitly published features are initial capabilities, as in the [first two DAGs](../contracts/first_run.md). Check collection, recording and result read permissions separately. The [placement planner](placement.md) decides independently whether to merge duplicate work.

1. **Declaration** includes normalized tags, match at least one (`any`) or every tag (`all`), per-port schema, units, event or bar rules, cardinality and fixed or following membership. Reject unsupported conditions. Keep queue addresses and current search results out of logical graph identity.
2. **Resolution** restricts candidates by world, domain, data cutoff, read grants and catalog version at resolution time. With `expect="one"`, wait on zero matches and report ambiguity on multiple matches. Expose only permitted candidates. Distinguish lookup failure from an empty result. Reject self-dependencies and cycles through other DAGs before binding.
3. **Application** binds the query ID to a resolution revision, actual stream IDs and versions, port order and effective start position. Record per-source positions and trigger order for multiple inputs. Updates must match both subscription scope and query conditions. Apply an identical revision and payload once, ignoring older revisions. Resolve again on a missing revision, conflict or absent match criteria. Hold decisions that depend on the affected set until membership and the transition position are verified. Applied read revocation blocks affected delivery and reuse.
4. **Following changes** from `[X@3, Y@2]` to `[X@3, Z@1]` records the last position of the old interval and first position of the next. Independent X features can survive if the checks above pass. Rebuild history for the new membership before recomputing a dependent correlation matrix. Report unready while warming up and never silently substitute Z for Y. Fixed subscriptions retain the original membership.
5. **Replay** restores the original list and every applied change in its recorded order. Hold reproduction if membership or input history cannot be established. Evaluating against today's catalog requires a new run ID.

The [recorded subscription example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/subscription.json) reads the sum of two published spreads in ticks per input. The result vector requires a ready window for every member. Membership changes record the previous end positions and first required positions in the new interval. Z starts without inheriting Y's history. A verified complete snapshot applies permissions and catalog. Missing or conflicting updates within the same query scope hold that subscription until another snapshot confirms it. Readers with publication-only rights can restore a window from published history. Recomputing spreads from source requires separate permission.

## Changes in inputs and versions

- Adding an optional field permits reuse only with evidence of equivalent consumer semantics and normalized inputs. Reject unit changes and conflicting schema declarations at the boundary.
- Matching a historical ID cannot qualify stored results with irrecoverable port bindings, code digest, timing or lineage. Recompute only if source data exists and [placement access conditions](placement.md) hold. If there is no permitted path, report why reproduction is unavailable.

## Ownership of shared production

The runtime owns publication rights and subscriptions per shared computation key. Production can outlive the first strategy to request a result.

1. When A and B submit concurrently, one producer obtains publication rights for the current generation. Each subscriber records its first required position and last applied output position.
2. When A stops and B remains, continue only under independent production authority with recoverable state. Otherwise hold the affected live subscription. Authorized history reads remain separate. A demand-driven producer records its committed position and releases ownership after its last subscriber leaves. An explicit collection DAG follows its own stop conditions.
3. On producer failure, fence publications from the previous generation. Restore each committed input position, required windows and the last published position. If restoration fails, warm up from source data only when authorized to access and reconstruct it. Otherwise hold.
4. During recovery, treat repeated output positions as duplicates only if their digests match. Pause delivery and reconcile conflicting digests or gaps. Reject late publications from a prior generation.
5. Resume delivery once the new producer has the required history and verifies continuity of the next result. Local computation results stay private to that execution.

[Replay verification](../verification/replay.md) compares independent and shared runs of A and B for values, input positions, readiness times, rejection reasons and missing results. Pure results using the pinned sources can arrive after the cut. Distinguish a delivery delay causing a consumer deadline miss from use of different lineage.
In a healthy shared interval, expect one computation per input position and one application by each consumer. Count recovery recomputation separately from publication and application.

## Extending a catalog during a subscription

The [recorded subscription inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/observation_vector.json) declare the spread operation’s port as `spread@1`, ticks and event timing. These also serve as defaults for older declarations. Hold decisions with the reason if any authorized tag match has incompatible schema, units or timing. Add new sources with a complete snapshot. Refuse changes to immutable versions, self-references and cycles. Distinguish `lookup_failed` from a successful empty result (`waiting_input`). Deliver no prior value in either state. Record the first position of the new set alongside the last position of the old set.
