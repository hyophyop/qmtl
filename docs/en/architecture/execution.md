---
spec_version: v2.0
---
# Execution authority and reservations on a shared account

Concept ID: `EXEC-RESERVATION`

The world defines a strategy's scope. Within that scope the venue executor decides **whether it can send this command now**. Strategies A and B in world W can subscribe to the same feature while keeping separate permissions, order state and reservations. Strategy C replaying the past has no authority to send on a real account.

## Owners of decisions and state

| Owner | Inputs and responsibility | Output |
| --- | --- | --- |
| World | [Strategy lifecycle](../contracts/core_loop.md), approved [allocation](portfolio.md), policy | Permissions scoped to strategy version, account, market and action, with limits, policy version and expiry |
| Strategy and planner | [Decision rules](decision_algebra.md) and read-only state | Proposed changes derived from a target or quote intent, with reasons |
| Account ledger | Cash, inventory, outstanding orders and unsettled obligations across all worlds and markets | One reservation authority per account, order attribution and ledger revision |
| Venue executor | Applied quote, fill and policy order, remaining quantities, reservation evidence | Keep, reject, request reconciliation or authorize a command for transmission |
| Venue adapter | Authorized command and supported market features | Return send records, responses, fill and cancellation notices as separate input events |

The executor declares venue-specific capabilities. For example, a Predict executor trial would distinguish exclusion of own quotes, nonce management, merging complementary positions and settlement conditions. A strategy requiring these features needs an executor verified for them. Requesting a merge alone cannot release inventory or establish settled cash.

The account ledger prevents worlds from claiming the same resource twice. Each executor owns its order state and requests ledger transitions. Each fill affects the ledger once. Ledger ownership and send authority remain with their respective owners when [computation placement](placement.md) changes.

### Consistent decision state

The strategy instance checks fill and correction IDs affecting the same order and attributed inventory, contiguous positions and pending events with both owners. In one process both views can be published in one transition. With separate owners, hold the affected [plan](decision_algebra.md) and new exposure until both receipts can be joined. Comparing revision numbers across owners is insufficient. On restart after one update, recover both views from the same event and trigger B1 once for that fill. Unrelated accounts need not wait.

## From proposal to transmission

1. Apply events in [input order](time.md). A pure function of prior state and event returns the next state, action and reasoning. Time and authority are explicit inputs.
2. For a position target the planner computes the difference after holdings and outstanding quantities. For quote refreshes it keeps orders with unchanged price, remaining size and conditions. An intervening partial fill requires a fresh plan.
3. Check action prerequisites. New exposure requires a current quote, continuous inputs, ledger revision, owner generation, policy, deadline and reservation. This includes the new leg of a replacement and exposure-increasing amendments. Record reasons for unsupported capabilities and missing inputs.
4. When a new reservation is required, the account ledger commits the limit check and reservation for conflicting resources in one transition. Requests carry a command ID, content fingerprint and expected ledger revision. Retries with identical ID and content return the original result. Reject conflicting content.
5. Immediately before sending, the executor rechecks the applicable policy, owner generation and deadlines. For new exposure, also recheck the **post-reservation revision**, reservation validity and latest quote. Require `now < expiry`. The adapter sends only a command that has consumed its single-use authorization. Reverse this reservation immediately only with evidence that nothing was sent.
6. If transmission is uncertain, retain the reservation and query order and fill records by the same command ID. Acknowledgement and execution are separate. A fill transfers its part of the reservation to actual usage or unsettled obligations. Never issue a fresh order to resolve uncertainty.

**[D5 · Revocation boundary](../design/README.md)** — Require expiring grants for new live exposure. Block new exposure as soon as the executor applies a revocation or the grant expires, whichever comes first. Resolve equal timestamps for application and dispatch checks by recorded executor transition order. Expiry blocks at equality regardless of ordering.

Policy specifies the maximum gap from world revocation commit to blocking. The executor must honor it even during a partition, accounting for remaining grant validity and clock uncertainty. Hold new live exposure if the gap is unspecified or cannot be bounded. Policies requiring an immediate stop at commit can use only paths proven to enforce that boundary.

Distinguish commit, publication, application per executor, consumption of single-use send authority and actual dispatch records. Application before consumption blocks even just after reservation. If consumption comes first, reconcile the possibly transmitted order. Without acknowledgement, application remains unconfirmed. Late older grants cannot restart execution.

**Canceling an existing order.** When a quote expires in [B1](sdk.md) or an operator requests a stop, quote expiry alone must not block an allowed cancellation with valid separate risk-reduction authority, target ID, owner generation and order channel. Do not implicitly approve policy-restricted cancellations such as removal of a hedge. A simultaneous timer and stop must not duplicate a pending cancellation for the same slot. Apply intervening fills and retain the remaining reservation until cancellation is confirmed. Unclear authority, target or channel requires permitted inquiries and operator escalation.

The [send path design](network.md) selects connections under these constraints and associates old-generation responses with their original commands.

### Recovery before transmission

**Before an external send is possible**, the command ID, content fingerprint, order and reservation linkage and authorization consumption state must be recoverable. Distinguish process failure from host loss. Host-loss coverage requires evidence outside the lost host. Do not transmit on a path that cannot provide the required recovery.

- After any wait for encoding or record preparation following reservation, perform step 5 including [unapplied events](time.md). Order final validation and single-use consumption as one transition. Restore its order relative to revocation, handoff and reservation changes. Exclude paths that allow transmission before recovery is assured or restore a consumed grant after failure.
- If a crash after consumption before the first byte, a partial write and a lost reply after acceptance are indistinguishable, reconcile all as uncertain. Missing ID lookup does not justify resending or releasing a reservation. Preserve capacity for simple cancellations and queries while respecting preceding fills, revocations and action checks on that order.
- History replication may run asynchronously within the recovery range of the original and consumer positions. Apply [saturation handling](placement.md) before replication falls outside retention. Only optional telemetry may be sampled under policy, with omission counts. Kafka acceptance or a local socket write alone cannot establish recoverability.

In the [recording continuation control](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_continuation.json), the same executor may extend a history it has verified. The journal owner’s committed history is authoritative. Inputs, outcomes, dispatch records, order and ownership scope must match. If persistence fails after computation, the provisional result cannot justify the next step or any dispatch. Revalidate from originals on restart or a change in history. Withhold reuse and dispatch on damaged evidence.

In the [partial write cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/confirmation_failures.json), commit consumption of a recording command and the journal position together. If the contents or position differ, roll back the change and return `recovery_required` even if the write reported no error. Preserve the reservation. Resume with the same key once recording works again.

[Already available recording inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/ready_dispatch.json) may commit together only if they can be offered again in order to the same account and journal owner and have no individual acknowledgement yet. Never wait for more input. At the head of the queue, at most one quote, one reservation and one send attempt can commit together, consecutively in that order. Some steps may be absent. Commit every other event individually. Grants, withdrawals, acceptance, fills, reconciliation and ownership transfer each form a boundary. Even a refused or repeated send attempt ends the prefix.

Consume only the committed length. Offer events that depend on earlier responses after those responses arrive. Per-event checks, limits, temporal order and command bytes must match individual processing. Never combine a repeated request ID as a new input. Check every row and the final position, then commit with existing durability settings before returning results and at most one command. Expose no new authority on failure. Resubmit the same prefix to continue at the first unconfirmed input. Reconcile a committed command of uncertain transmission as an existing obligation. This recording boundary cannot defer live expiry or withdrawal.

### Orders still active during amendment

For each venue, product, API and effective rule version, the adapter specifies activation delay and exceptions, cancellation and amendment windows, whether the old order remains active, total versus remaining quantity and evidence of effect. Hold the change if prerequisites are unknown. Match batch replies by command ID regardless of array order and reconcile against order and fill notices.

In a synthetic case, request a price amendment on an active buy for 10. After acknowledgement the old order remains active, fills 4 and the amendment is rejected. Inventory increases by 4 and 6 remain open. Duplicate notices have no further effect. Reserve all possible concurrent obligations if old and replacement orders can coexist. If cancellation is restricted while pending, retain withdrawal intent and recheck current leaves and authority when permitted. Request or acknowledgement alone must never release reservations.

### Recording dispatch boundary tests

Rule 1 in the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/dispatch_recovery.json) models a synthetic spot market. Activation follows acceptance by 20μs with an immediate `post_only` exception. Cancellation is possible from 10μs after acceptance. The existing order remains effective during amendment. Total quantity includes prior fills. Convert separately for the control that accepts remaining quantity. Hold changes when the quantity interpretation or rule revision is unknown.

Change one prerequisite at a time during record preparation and check consumption and transmission. On a sender process crash, recover the original record on that host. On sender host loss, exclude all its records and reconcile using another host's pre-dispatch commitment. A separate kernel on one machine establishes no claim for physical machine or regional failure tolerance.

### Recording quote resync and late acceptance

In the [source and notice ordering examples](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/dispatch_ordering.json), the recording executor checks each market's source session, sequence and original expiry. This boundary receives only normalized quote positions. The [receiver](../contracts/market_data.md) checks price and size equality. Sequence numbers here refer to recording positions with guaranteed successors.

- The executor must retain the highest valid sequence and its expiry through disconnects and gaps. An already expired next quote invalidates the previous position. Expiry is exclusive. A duplicate must not restore a missing input or extend validity.
- Reject a lower position as `stale_quote` and retain the current one. Conflicting expiry at the highest position gives `quote_conflict`. Repeating that position cannot resolve it. Broken continuity blocks new exposure and repricing with `gap`.
- `resync` denotes a verified full snapshot of this market. After a gap it must match the highest position and original expiry or advance further. Conflict requires a higher position. Start a new source session explicitly through resync. Physical reconnects do not change source sessions. Reject superseded sessions as `retired_session`. This does not recover historical mandatory decisions.
- When detailed acceptance precedes a fill, allow fills and amendments from the activation boundary above. Simple cancellation has a separate restriction. A fill already applied to both sides before acceptance proves effectiveness. Late acceptance must not restart activation or cancellation waits. Count each applied fill once. Conflicting acceptance conditions or acceptance contradicting a final rejection of the new order yield `conflict` without changing confirmed state. A bare `ack` contains no activation terms.
- Verify original journals only with their original kernel. A different build must not extend kernel-bound history or reissue its commands. Hold damage or mismatch with `recovery_required` and reconcile existing obligations from the original history.

### Action limits in the recording World

In the [fixed samples](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/campaign_risk.json), `institutional@1` subtracts held lots and outstanding buys from the allocation for one [campaign](../contracts/core_loop.md) slot. Orders awaiting cancellation still count. A limit of 7 with 2 held and 3 outstanding leaves 2. One fill still leaves 2. A confirmed cancellation of one then leaves 3. This amount alone cannot authorize transmission.

The World operator submits `op="review", action="limits"` with the run, expected revision, proof, action start `at_ns` and `attempt` to obtain a read-only decision over the same recorded book. This creates no request ID or reservation. Reject a start after the current check. Scope the result to World, run, account, market and authority revision.

- `["expose", lots]` has one second at most and must precede approval expiry. Deny pending application, withdrawal, a [reevaluation hold](../contracts/core_loop.md) or excess size. At append, the same World also checks the assessed peak against the actual ledger allocation and rechecks current authority.
- `["reduce", order, lots]` has two seconds for outstanding size in this slot with no pending cancellation. `["inquire"]` has three seconds for inquiry alone. `["reconcile"]` has four seconds for reconciliation alone. Evaluate these independently of new exposure. A stop cannot erase obligations or extend authority.
- Deadlines include the last permissible instant after adding the budget to the start. The durations in seconds only apply to this finite recording exercise. The executor separately checks prior inputs, path, deadline and write recovery even after a favorable World decision. This result grants no live authority and establishes no processing time or latency bound.

## Limits and cancellation races

Check cash, available inventory and risk limits in their respective units. For each resource, available capacity equals the limit less committed usage and maximum remaining obligations. Include fees and unsettled amounts once. If a reduced limit makes capacity negative, report the excess and block new use.

The synthetic case below has unit cost 1, additional fees of 0 and a limit of 6. Check a replacement of 5 separately from the original order. Rows specify expectations immediately after each event.

| Event | Used by fills | Reserved | Available | Expected action |
| --- | ---: | ---: | ---: | --- |
| Submit original order for 4 | 0 | 4 | 2 | Track order |
| Request cancellation and propose replacement of 5 | 0 | 4 | 2 | Reject replacement |
| Receive fill F for 1 | 1 | 3 | 2 | Adjust remaining quantity |
| Receive F again | 1 | 3 | 2 | Record duplicate, no extra charge |
| Lose cancellation response | 1 | 3 | 2 | Request reconciliation |
| Confirm final cancellation and cumulative fill of 1 | 1 | 0 | 5 | Release remaining 3 |
| Fresh proposal for 5 meets all other conditions | 1 | 5 | 0 | Reserve and authorize send |

If two markets request the final 5 concurrently, only one ledger transition succeeds. Reevaluate the other request at the new revision. Independent resources require no global ordering. An alternative with delegated per-market budgets must charge the entire delegation against the parent limit first and prohibit redistribution until confirmed return.

### Cash, inventory and fees in the recording ledger

The [new and cancel control](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/account_resources.json) uses revision 1 of the spot recording API `recording_new_cancel`. Preserve new orders, cancellations, acceptance and fill handling. Reject repricing with `unsupported_amendment` before consuming issue authority. Keep the original order and reservation. Do not cancel and replace automatically.

The [independent control](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/account_resources.json) uses two markets on one account. Cash and each inventory row give settled balance, open reservation, payable, receivable and available, in order. Available equals settled balance less open reservation and payable. The risk row gives cumulative fills, open quantity and remaining gross allowance. The allowance in this control limits cumulative traded quantity. Sales and settlement do not replenish it.

- A funded account fixes a positive limit price per order, direction and maximum fee per lot. Amounts and quantities are integral. Reserve limit consideration for buys and market inventory for sales. Both reserve maximum cash fees and gross quantity in the same transition. Until an amendment takes effect cover the larger obligation across old and proposed prices. If any resource falls short, withhold the entire request. Existing quantity-only controls without a resource specification cannot sell.
- A trade notification binds order ID, fill ID, size, execution price and total fee. Reconcile out-of-bound prices or fees and inconsistent reuse of an ID. Move only confirmed quantities from open reservations to unsettled payables and receivables. Include fills during cancellation in the cumulative check and release only extinguished obligations, including proven non-transmission and final cancellation. Do not spend an unsettled receipt.
- On contradictory fill evidence for an issued order, retain the order and fill IDs as unresolved. Across handoff and restart withhold new exposure on that account and prevent release or settlement of the disputed obligation. Keep separately authorized cancellation requests and queries available. Require reconciliation authority in the current generation and valid details or confirmed absence for the same order and fill. Absence cannot erase a recorded fill. Do not automatically reapply a cancellation confirmation withheld before reconciliation.
- Retain notices while only one of the order and inventory owners has applied a fill. Compare exact duplicates against recorded fills including that staged fill. Keep conflicting and additional notices for issued orders pending reconciliation by order and fill ID. When the two owners agree, publish just the staged fill. The remaining notices cannot change reservations or settlement until reconciled.
- Settle the payable and receivable for the same order and fill together, once. Preserve attribution across settlement order, handoff and restart. This covers a spot control on the recording adapter. It makes no assumption about fees or settlement at a live venue.

## Revoking only B in a joint order

**Separate orders per strategy are the initial control.** With account limit 12, unit price 1 and zero costs, A requests 8 buys and B requests 4. Start after 6 fills, with 4 attributed to A and 2 to B. The world revokes only B's authority for new exposure. The venue executor uses separate risk-reduction authority to amend or cancel. The account ledger commits usage and reservations. Neither the strategy nor the shared producer may dispatch externally.

Pairs denote `(A, B)`. Assume 2 additional fills at the same price after the reduction request and before confirmation. Inject 1 per order in the separate control. In the joint order use positions 7 and 8 of the [sequence fixed before dispatch](portfolio.md). In all cases block new and replacement commands for B from the instant revocation applies.

| Path and event | Command or transition owner | Cumulative attribution | Remaining reservations | Available |
| --- | --- | --- | --- | ---: |
| Common · initial 6 fills | Ledger books fills | (4, 2) | (4, 2) | 0 |
| Common · apply B revocation | Executor blocks B and retains obligations | (4, 2) | (4, 2) | 0 |
| Separate · cancel B | Executor requests cancellation of B alone | (4, 2) | (4, 2) | 0 |
| Separate · 2 more fills | Ledger applies 1 to each order | (5, 3) | (3, 1) | 0 |
| Separate · confirm B cancellation | Ledger releases B's remaining 1 and retains A | (5, 3) | (3, 0) | 1 |
| Joint reduction · request 6 remaining down to 4 | Executor specifies expected leaves and revision | (4, 2) | (4, 2) | 0 |
| Joint reduction · 2 more fills apply first | Ledger books fills, executor confirms stale amendment rejected | (5, 3) | (3, 1) | 0 |
| Joint reduction · request 4 down to 3 and confirm | Executor reconciles, ledger releases only B's remaining 1 | (5, 3) | (3, 0) | 1 |
| Joint full cancel · request | Executor requests cancellation of the entire order | (4, 2) | (4, 2) | 0 |
| Joint full cancel · 2 more fills | Ledger applies original sequence | (5, 3) | (3, 1) | 0 |
| Joint full cancel · confirm cumulative 8 and cancellation | Ledger releases 3 for A and 1 for B | (5, 3) | (0, 0) | 4 |
| Joint full cancel · repropose A's remaining 3 | Order planner recomputes from latest target and state | (5, 3) | (0, 0) | 4 |
| Joint full cancel · new A order | Ledger reserves again, executor rechecks and sends | (5, 3) | (3, 0) | 1 |

Each branch starts from the two common rows. If reduction succeeds first with no additional fills, attribution is `(4, 2)`, reservations `(4, 0)` and available capacity 2. A lost response does not establish rejection. Reconcile the amendment boundary, cumulative fills and leaves before retry or release.

Separate orders preserve A's standing order. Consider joint reduction only with evidence for conditional resizing and the attribution boundary. Record whether the venue preserves priority. Full cancellation loses A's priority and the new proposal may fail. Compare cancellation, amendment and resubmission counts, costs and A's quoting gap to separate orders. Hold joint orders if priority loss is unacceptable or no path preserves revocation, reduction authority, reservations and attribution. Consider internal netting separately only when both transfer legs can be reconciled.

The [independent branch controls](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/joint_order.json) assume a synthetic reduction rule preserving A's priority upon confirmation. Hold aggregation without separate cancellation or reduction approval or verified priority and attribution boundaries. Report command counts and quoting gaps even with zero per-command cost.

## Suspension and recovery

| Condition | Permitted actions and recovery |
| --- | --- |
| Authority expires or is revoked | Block new exposure and replacement. Cancellation needs separate risk-reduction permission. Queries and reconciliation require read permission. Escalate to an operator if it is also missing. |
| Sequence gap or excess delay | Block new exposure. Permit explicit coalescing only for full snapshots. Preserve incremental quotes, fills, cancellations and authorization transitions. Restore missing inputs and recheck order and freshness. |
| Restart or ownership transfer | Invalidate the previous generation's send authority. If the send boundary cannot exclude the prior owner, hold the new owner's sends too. Reconcile late fills from prior generations against the original order. |
| Conflicting responses or interval rollover | Carry uncertain obligations into the next interval. For conflicting content under the same fill ID, suspend automatic application and retrieve evidence. |

Resume only after confirming valid authority, continuous inputs, ledger and order reconciliation, and acceptable latency. For each transition record the input ID, application sequence, before and after revisions, reservation changes, command ID and rejection reason. [Execution replay](../verification/replay.md) locates the first divergence in these records. Trials end transmission at a recording adapter or an isolated local socket.
