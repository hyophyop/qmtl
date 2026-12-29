---
spec_version: v2.0
---

# Observation time and temporal alignment

Concept ID: `TIME-OBSERVATION`

**Freeze the source and state versions for a decision first.** With the same initial state, contract and applied history through the same cut, later inputs cannot alter the selected observations or their pure results. Runtime delays can affect deadlines. New prices and authority can affect dispatch. Preserve completion times and the application trace to reproduce those verdicts. Apply the same rule to [shared computation](computation.md) and independent execution.

## Records that define a decision

| Record | Meaning | Use in selection |
| --- | --- | --- |
| Event time | When the event happened at its source | Determine the value's reference time and age. Distinguish bar close from confirmation. |
| Receipt time and position | When and in what order the observation boundary received an input | Reconstruct arrivals through the decision. Preserve late receipt even for earlier event times. |
| Application time and position | When and in what order the state owner validated an input and applied the transition | Exclude queued inputs. |
| Source availability | First position satisfying all receipt, confirmation and application conditions for the port | Independent external features require their own arrival and application evidence. |
| Input freeze `cut` | Event pinning the source position vector and state and policy revisions for a trigger | Keep the selected inputs. Never reread the latest value during computation. |
| Computation completion | When a result derived from the cut reaches a consumer in usable form | Distinguish computation from delivery. Require matching sources, build and cut. |
| Decision completion and deadline | Finalization after required computation and decision work, and the last allowed time `D` | Accept `completion ≤ D`. Prespecify the origin and budget. |
| Final send check | Executor reevaluation against latest applied state | Check gaps, quotes, authority, reservations and expiry according to [action prerequisites](execution.md). Record the dispatch outcome. |
| Dataset cutoff | Selection of a dataset and revision history for replay | Each decision has its own readable range within the selected dataset. |

Record the trigger ID, receipt and application positions per input, selected versions and time policy version for each decision.
Preserve units, precision and clock source. Comparing distinct clocks requires a common basis and evidence of conversion.
For simultaneous arrivals, respect per-source sequence and actual application order. Never compare sequence numbers across independent sources.
Even at the same timestamp, a value applied beyond the fixed range can first enter a later decision.

## Computing the spread after fixing Q41 inputs

On one monotonic clock, apply Q41 with ask 9 and bid 4 at `0μs` and freeze inputs at `1μs`. Q42 arrives at `2μs`. The spread from Q41 finishes at `3μs` with value 5 ticks and the decision completes at `8μs`. Requiring completion before the cut loses the valid spread. Rereading quotes during computation can mix in Q42.

Test earlier production on the same source application clock too. Q41 applied at 0μs, computed at 1μs, frozen by the consumer at 2μs and delivered at 3μs is usable with identical input, lineage and value. A result already delivered is also usable. Production cannot precede application, delivery cannot precede production and the decision must wait for both delivery and the cut.

Inject the following events on both independent and shared paths. Assume a baseline budget of 10μs from Q41 application. Include post-publication delivery and validation on the shared path.

| Control | Expected result |
| --- | --- |
| Matching Q41 lineage, decision at 8μs | Accept 5 ticks. Preserve Q42 as a separate required decision. Exclude fills applied after the cut from Q41 inventory. |
| `D = 8μs` or `D = 7μs` | The former meets the deadline. The latter yields `deadline_exceeded`. Late results cannot authorize new exposure. |
| Publication at 3μs, delivery at 11μs | Record a miss at 10μs. Retain the late result only for comparison. |
| Shared result from Q42 or a different build | Reject even if the value is 5. Use a permitted alternative only if it can finish within budget over the identical cut. |
| Independent external feature first observed at 3μs | The required input was absent at 1μs, yielding `unavailable`. Compare to a control with the feature already applied by 1μs. |
| Revocation applied before send or an applied Q42 invalidates the price premise | Preserve Q41’s decision. The [executor](execution.md) refuses dispatch. Pending required events also need continuity and freshness checks before proceeding. |

Separate trials varying only completion delay on identical inputs. Count unavailability, rejected lineage, deadline misses and dispatch denials separately.

## Quote events and bars

Identify an event by source, stream, session and sequence. Sources without contiguous numbers must declare equivalent evidence for duplicate and gap detection.
Preserve distinct events even with identical timestamps. Quote intervals alone cannot establish a gap.

Keep direct best quotes and best quotes derived from depth on separate channels. Selecting the first or last row at a common collector timestamp is a separate aggregation. With no source sequence, file order and row numbers can verify [load replay](../verification/replay.md) after capture. They cannot prove lossless capture or actual cross-market application order.

| Input contract | Application rule | Overload or gap |
| --- | --- | --- |
| Every event | Apply each valid new event once and record a decision. No order is a valid outcome. | Record pending positions. Block new exposure in the [executor](execution.md) if the delay limit is exceeded. |
| Latest full snapshot | Coalesce only independent snapshots explicitly permitted by the strategy. Record the skipped range and retained ID. | Check order first and distinguish coalescing from actual loss. |
| Quote deltas, fills, cancellations and authority | Preserve order and individual effects. Arbitrary merging is forbidden. | Hold deltas beyond a gap. Restore from a verified snapshot and subsequent sequence or replay the missing events. |
| Bar aggregation | Assign raw inputs to specified intervals and check closure and confirmation. | Distinguish intervals with no events from missing input. Create a new version for corrections. |

Apply slower external features locally as update events. Preserve reference time, availability, applied position, version, lineage and validity interval. A decision can read only valid values inside its frozen cut. If none qualifies, report unavailable without waiting to insert the next update. Apply a fallback only when explicitly specified.

See the [multi-connection contract](../contracts/market_data.md) for selection and recording when the same event arrives over several paths.

### Controls at the receipt boundary

Starting at `t₀ = 1700000000000 ms`, inject sequence `i = 0…19` at `t₀ + i × Δ`. Assume all other inputs for per-event decisions are ready.
The table gives expected [replay test](../verification/replay.md) outcomes. **50ms is the arrival interval.** Set strategy deadlines and queue budgets separately.

| Input | Expected application and decision |
| --- | --- |
| Δ = 50ms, 20 events in one second | 20 applications, 20 decisions, zero false gaps |
| Δ = 1000ms, 20 events across 20 seconds | 20 applications, 20 decisions, zero false gaps |
| Explicitly aggregate the 50ms input into a one-second bar | 20 raw events, one bar after confirmation of `[t₀, t₀ + 1s)` |
| Missing 7, then 8 arrives | Detect the gap at 7 and withhold decisions requiring continuity |
| Separate cases for duplicate 7 and reversed 8 and 7 | Zero duplicate applications. Detect the gap on reversal and recover in order 7, 8. |

## Handoff from stored history to a live subscription

Concept ID: `TIME-HISTORY-HANDOFF`

Pin the [subscription resolution](computation.md) and starting position per source, stream and session. **H** is the last contiguous readable position from that start with verified order and content. Track receipt, publication, write acceptance, query visibility and consumer application separately. Neither the maximum timestamp nor the last write response establishes H.

1. First secure a live buffer or a replayable log position. If coverage between the subscription start and H cannot be established, recover the missing range first.
2. Apply history through H under the same version and warm up the window. An overlap is a duplicate only when identity and content digest agree. Quarantine conflicting content for the same ID. An explicit correction is a new event linked to the original.
3. Apply contiguous inputs from the successor of H. Use an H vector and the strategy’s actual application order across sources. Restart must restore committed positions, duplicate evidence, state and resolution version together. Hold affected calculations and new exposure if buffer overflow, a session change or expired retention leaves continuity uncertain.

In the [QuestDB fixture](../contracts/first_run.md), [WAL application](https://questdb.com/docs/cookbook/operations/check-transaction-applied/) is evidence of visibility. Check source sequence gaps separately. Preserve conflict and correction evidence because [key deduplication](https://questdb.com/docs/concepts/deduplication/) can overwrite earlier content.

## Selecting a completed bar

Consider versions whose receipt, application and availability are established within the decision's observation range. Exclude unconfirmed bars and bars closing after the reference time. Match the requested instrument and interval.
Return the input positions considered along with the selected value or reason for unavailability. Insufficient evidence of receipt or confirmation cannot establish a valid input.

**[D3 · Default selection](../design/README.md)** — Require the last close scheduled by the declared interval and trading calendar at or before input freeze. If that bar has yet to be received, applied or confirmed, return unavailable. Never require a close outside the calendar during a market break.

Fallback requires the strategy to declare both permission and a maximum age. Reject a fallback request missing the limit at submission. Choose the latest eligible bar. Age from close to freeze may equal the limit. A required contiguous window cannot skip internal gaps.

Record the interval, calendar version, selection policy and any age bound in the graph and replay record. Receipt order may establish arrival before the cut without establishing elapsed time. Exclude a bar lacking required timing, receipt or confirmation evidence. Later arrivals cannot change earlier decisions.

### Default versus explicit fallback

Both policies see the same one-minute bars. The control allows an older bar up to 62 seconds old. All times use one clock. Confirmation and application occur on receipt unless specified otherwise.

- Bar A closes at 10:00:00 and arrives at 10:00:01.
- Bar B closes at 10:01:00 and arrives at 10:01:05.

| Input freeze | Default | Fallback allowed | Evidence |
| --- | --- | --- | --- |
| 10:01:01.999 | Unavailable | A | B absent, A aged 61.999 s |
| 10:01:02.000 | Unavailable | A | B absent, A aged 62 s |
| 10:01:02.001 | Unavailable | Unavailable | B absent, A stale |
| 10:01:05.000, B received before application | Unavailable | Unavailable | B unapplied, A stale |
| 10:01:05.000, B applied and confirmed | B | B | B aged 5 s |
| 10:01:06, variant with unconfirmed B | Unavailable | Unavailable | B unconfirmed, A stale |

In the variation without B's receipt time or any alternative receipt evidence, exclude B and record the missing evidence.
Record retrospective recomputation under a separate run ID and dataset version.

## Observation vectors for recorded subscriptions

Apply the [independent multi-source inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/observation_vector.json) to a [current binding](computation.md). The example uses μs.

1. `protect` takes a query and resolution, clock and time policy and each source’s name, version, writer generation, start and protected live start. Derive H from the verified contiguous publication log. If live coverage starts after the successor of H, require recovery before starting. This consumer reads history at protection time. Keep publication time separate from receipt.
2. `receive` records a published value’s position, time, ticks and correction reference. Apply identical overlap once and quarantine conflicting content at one position. A correction is a new input referring to the original applied position. `apply` advances only the next position of one source. Validate clock, policy, event, receipt and application times.
3. `freeze` records a trigger, state, binding and time policy revisions, per-source receipt high water and applied positions, selected values and global application ranks. Exclude unapplied arrivals even at equal times. Hold decisions until history is applied and gaps are filled. On overflow report the lost interval and resume after recovery from verified publications. Writer, binding or permission changes invalidate the previous vector. A retry cannot change the original history.
4. `publish` and `receive` compare position, time, ticks and original reference. Supply `corrects` only for an explicit correction. It must point to an earlier positive position in the same source version. Retain the reference through history protection and recovery and apply the original first. Reject a correction whose original is outside the protected range. A correction may predate an earlier ordinary event. Ordinary events remain ordered by time.
5. Publishing X4 directly after X2 holds decisions and preserves receipt and application positions. The same writer generation must verify X2 and its tail with `restore` and publish X3 and X4 in sequence. Reading missing rows with `recover` still requires separate application. A held trigger remains available. This procedure cannot undo a conflict, loss of access or a generation change.
