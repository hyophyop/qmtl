---
spec_version: v2.0
---

# Logical subscriptions and commands over physical connections

Concept ID: `PLAN-NETWORK-PATHS`

**M11–M13 proposal** · Authors can see how many decisions a quote triggered and which commands consumed an executor grant. Operators can trace the connections and waits involved. Multiple routes may carry copies of one quote. Only one path may issue an external write for one command. Check [support](implementation_traceability.md) and live approval separately.

## Running a strategy on other paths

| Direction | Logical facts to preserve | Physical choices and evidence |
| --- | --- | --- |
| Receive | Source, channel, symbol, observation policy and lifetime, event ID within the source session and normalized content | Plan revision, replicas and symbol groups, connection and generation, receipt and validation order |
| Send | Account, market, action, command ID and content fingerprint, target order, applicable reservation and single-use grant | Adapter pool and generation, connection and stream, preparation and write attempt, byte boundaries and response times |

Keep addresses, pools and scoring functions out of the [logical strategy graph](sdk.md). Source sessions, events and commands belong to run history. Changing a path may change which inputs become available first or whether a deadline holds. Look up the requested plan, applied revision and evidence by run ID. Replay follows the recorded inputs, order and outcomes. Record a new run for experiments that select other paths.

[Service boundaries](architecture.md) apply in both modes. The planner identifies eligible paths. The receiver and venue adapter each manage their sockets and timers. Common rules require neither a dedicated service nor a remote call per quote. Path management has no authority to decide strategy actions, grant world approval, reserve capital or reissue commands.

## Receiving one observation from several copies

The [market data contract](../contracts/market_data.md) defines channel identity, first valid copies, ordering, omissions and recovery. A physical reconnect does not advance the source session. One socket can serve several symbols and several sockets can serve one symbol. Link three positions in the record.

1. The receiver tags complete messages with connection, generation, receipt sequence and time. Only copies that pass format, range and generation checks reach the owner of the logical stream’s order.
2. The owner pins the chosen copy, original expiry and selection sequence. Preserve choices committed before replacement and exclude new arrivals from retired generations. Duplicates extend neither lifetime nor decision count.
3. Each consumer has its own [input position](time.md) and wait limit. A stalled consumer cannot inherit another reader’s committed position. A channel with different depth, quantities, triggers or gap detection is a separate observation. Reconcile private fills and cancellation notices against the relevant order.

## Sending one command on a single path

The [executor and account ledger](execution.md) own final checks, grant consumption, reservation release and recovery. Path generation, order owner epoch and world approval revision are independent.

| Boundary | Permitted action and recovery evidence |
| --- | --- |
| Preparation | Warm with permitted reads and pick a route. Acquiring a connection or stream slot grants no authority to send. After failed preparation, another eligible candidate is possible while the grant is unused and a write was impossible. |
| Before issuance | After waits, recheck route, generation, deadlines and action prerequisites. Bind the selected path and attempt ID to the command and pre-send commit. Earlier revocation or expiry blocks issuance. Only hand the command to that path after committing consumption and recovery evidence. |
| After consumption | Continue a partial write only on its original path. Disable automatic retries, redirects and parallel duplicate writes. On interruption or a lost response with uncertain outcome, keep the obligation open, query and reconcile by original command. |
| Termination and late notices | Return pool capacity once at the first body completion, error or abort. Headers, a completed write and slot release each leave capital reserved. Attribute responses and fills from prior generations to the original order and prevent double application. |

Keep capacity for plain cancellations. Preserve checks for intervening fills and risk reduction authority. The cancel and new legs of replacement have separate command identities. Track local dispatch, venue acceptance, activation, fills and final cancellation separately. Replay and mock trials send no external orders.

## Route changes and resource budgets

- **Fixed requests** retain the market data contract’s `connections` value as the recovery target. Only consider exploration and shrinkage under a plan allowing distinct healthy minimum, recovery target, exploration cap and overlap headroom. Share a committed new target with recovery before closing surplus connections.
- **Connection limits** count a shared socket once and include connecting, active, closing and overlapping candidate connections. Check applicable venue, public IP, key and account limits separately for connection attempts, subscriptions and control messages, queries and warmups, and orders. Usage survives restart and pool changes. Where aggregation is unavailable, explore only within allocated headroom.
- **Selection** is a pure function of observations from actual subscriptions up to the cutoff, plan revision, generation, time and remaining budgets. Return keep, prepare, switch or hold with reasons. Recheck preconditions at the effect boundary. Discard candidates with stale scores or insufficient remaining budgets.
- **Routine replacement** verifies subscription readiness and the first valid copy, activates the new generation, then drains the old one. Keep the healthy route if headroom is insufficient. Exploration and warmups must preserve capacity for recovery, mandatory control replies, cancellation and reconciliation. If usable routes are lost, hold affected inputs and actions under their respective contracts.

### Recovering a recorded replacement

The [replacement](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/path_handoff.json) selects six paths including the required route from [prior observations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/path_experiments.json). Only recorded market inputs change paths. The [dispatch control](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/network_paths.json) keeps an unresolved command in its independent executor journal. This exercise has no external socket or order effects.

- Retain the generation floor of every observed route, including those outside the initial selection. Route 7 returns at generation 2. While preparing to replace route 5 with 7, keep the recovery target unchanged until the first valid copy. Charge one slot, attempt and control at preparation. Only a current-generation copy received after joining can trigger the change. Recheck the cut, recovery reserves and generation immediately before switching.
- An identical first valid copy of 41 changes only the path. Update 41 still expires at 1,015µs based on its original reception. A retired copy cannot claim update 42. The old slot remains occupied until close is confirmed. Attempt and control debits remain.
- Recover at each boundary by checking the initial target, decision basis, input and outcome history, picks and generation floors. Retries cannot add debits or publications. Reconcile an already consumed command against its original path and order. Authority and reservations stay with the executor.

## Reducing work per event

| Boundary | Work to prepare or combine | Checks that must remain |
| --- | --- | --- |
| Receive | Assign connection and symbol owners at subscription time. Share immutable normalized values after selection within permitted scopes. | Current generation and content agreement, order, expiry and reader permissions. Limit the effect of a slow reader pinning a buffer under the [placement contract](placement.md). |
| Select and apply | Reduce handoff queues within one owner. Commit bounded sets of ready records together without waiting to fill a batch. | Order and durability of each choice and application. Recover committed choices without repeating completed decisions after interruption. |
| Send | Prepare per-pool shortlists and static encoding fragments. Avoid scanning all paths or acquiring a global lock per command. | Slot ownership, final content to sign, remaining time and authority. Bound candidate rechecks under contention. |
| Statistics | Read fixed-size aggregates maintained by path owners periodically. Avoid polling all paths for each operation. | Update time, missing samples and revision. Shed diagnostic samples first if collection falls behind. Retain mandatory history. |

## When overhead rises

Exclude disabled workers, timers and buffers during plan preparation. Frequent operations read only prepared immutable configuration and bounded state. Keep search, score refresh and detailed diagnostics off the critical path. Serialize only the parts required to order shared state, debit shared limits or transfer authority to issue.

[Technique trials](../verification/network_cost.md) check observation, authority, recovery and each consumer’s deadlines first. Include preparation and transition in [placement costs](placement.md). On overrun, stop optional work. Apply the previous eligible configuration to new work and reconcile outstanding commands on their original attempts. If the old configuration also fails, hold affected work with reasons.

In the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/network_paths.json), the first path to receive quote 41 differs from the first to validate it. In the other direction, losing the response after changing the send path never justifies writing the command again.
