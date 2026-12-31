# One market data stream from multiple WebSockets

Concept ID: `CONTRACT-MARKET-DATA`

**M10 research contract** · The [Python and Rust SDKs](../architecture/sdk.md) receive the latest public Binance Spot best bid and offer. [Verified coverage](../verification/receiver.md) includes reception, decisions, recording and recovery. The [executor and ledger](../architecture/execution.md) continue to reconcile private orders and fills.

## Choosing the number of connections

These declarations receive the same subscription over four connections. See the [examples and verification steps](../verification/receiver.md).

```python
quotes = Binance.book_ticker("BTCUSDT", connections=4)
markets = Binance.book_ticker(["BTCUSDT", "ETHUSDT", "SOLUSDT"], connections=4, shards=3)
```

```rust
let quotes = Binance::book_ticker("BTCUSDT").connections(4)?;
let markets = Binance::book_ticker(["BTCUSDT", "ETHUSDT", "SOLUSDT"])
    .connections(4)?.shards(3)?;
```

- `connections` sets the target number of connections carrying the same subscription per symbol group. It defaults to 1. `shards` sets the number of nonempty groups. The [planner](../architecture/placement.md) chooses it when omitted. Each symbol belongs to one group. The second example requests 12 physical connections before sharing, four paths per symbol.
- Both settings take positive integers. Reject booleans and floats. Before opening connections, explain and reject requests for more groups than distinct symbols, unsupported combinations of channel and observation requirements, and plans exceeding venue or host limits. Never silently reduce a requested count.
- Both SDKs submit the same logical source and a separate request for its reception plan. Source, channel, symbols and observation policy belong to the graph. Connection count and group placement belong to the execution plan. Reusing a request ID with changed settings is a conflict. Expose the plan version, group membership, requested and active counts and reasons for shortfalls. Changing only the count preserves graph identity. Recheck actual input lineage and timing.

### Research reception plans and status

`Binance.book_ticker` and `Binance::book_ticker` only declare a source. Specify latest snapshot observation with `latest(ttl_us, minimum_bps)`. The lifetime must be a positive integer and the threshold a nonnegative integer. Symbols use uppercase Latin letters and digits. For a valid quote the first research rule `spreadBps@1` reports `wide` when `10000 × (ask − bid) ≥ minimum_bps × bid` and `narrow` otherwise. Compare prices and quantities as positive decimals. Hold with `expired` starting at receipt plus lifetime. A market data decision grants no order authority.

In both SDKs `register_market` accepts a `receive` plan in the `research` world. Review does not open a socket. `resume` rechecks read access and capacity before requesting public connections. `lookup` returns status and the latest decision. `trace` returns the evidence behind it. `unsubscribe` ends this consumer. Repeating a stopped request cannot revive it. Use a new request ID for a new subscription. Submitting another plan under the same request ID yields `request_conflict`. After uncertain acceptance or resume, check the same ID first.

Plan version 1 sorts distinct symbols lexically and distributes them round-robin. The default research host budget is 64 symbols per connection and 32 concurrent connections per project. Automatic placement uses the fewest groups within the limit. Account for sharing when no extra connection is needed. The requested replication count and any explicit group count must be honored. Follow [public stream limits](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md) as well. Other processes using the same IP require separate accounting.

In the [status comparison](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_receiver.json), active counts are subscribed public connections in the current generation. A socket alone cannot make an observation ready. Distinguish connection shortfalls, waiting for the first valid copy per symbol, expiry and recovery holds. After service restart reconcile saved selections and applications and stay disconnected until explicit resume. After total disconnection, latest snapshot recovery requires a verified update newer than the last applied one. Retired copies and older IDs cannot extend validity.

### Reading execution history

In both SDKs `market_history` checks read access and returns committed rows for the same run and symbol in ordinal order. The first page fixes the last ordinal and digest. Request 1 to 256 rows per page. Pass the returned `next` unchanged to continue. The last page has a null `next`. Reject cursors for other runs or symbols. Missing rows or a missing endpoint cannot count as a shorter success. New observations cannot move an established endpoint. Reads remain available after unsubscribe. Above 64 symbols, `trace` summarizes each symbol by row count and digest. Use this query for individual rows.

In the [history case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_receiver.json) selection and application of update 44 precede three omissions at the queue limit, 47, 49 and 52. The hold spans the first and last IDs actually skipped. The count is independent of the ID difference. Further omissions during a flush continue in subsequent records. The first application after the hold, 57, represents the restored snapshot. No decisions are manufactured for the hold. Even when 60 is applied after the first query, the original read ends at 57.

## First valid copy and application order

```text
N connections → validate and select copies → logical stream → freeze each consumer's inputs → decide
```

At the connection boundary, stamp receipt time, connection ID and generation and validate the message. One owner orders events per source, stream, symbol and source session. Reconnecting a socket preserves the source session. Selection is a pure transition from prior state and explicit input to the next state and a choice to deliver, ignore, hold or request recovery. The runtime handles sockets, clocks, recording and resubscription. Keep SDK and remote planner calls out of per-quote processing.

**First** refers to the order in which the owner confirms valid copies. A later arrival may finish validation sooner. Record actual processing order even for tied timestamps. Record the rejection of a malformed message without reserving its ID. Do not wait for the remaining paths. If a predecessor is missing, retain the selected copy's receipt evidence and hold application.

When event identity and normalized content match, keep the duplicate out of strategy queues. Compute [B1 expiry](../architecture/sdk.md) from the selected copy's receipt time. Duplicates neither trigger another decision nor extend expiry. Preserve distinct events with equal values. Quarantine differing content for the same ID. Preserve earlier decisions even when a conflict surfaces later. Identify the affected position and block new exposure depending on that input until reconciliation.

### Channel guarantees

The adapter declares identity, order and recovery evidence according to the [Binance Spot specification](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md). Verify the channels independently.

| Channel | Selection and recovery |
| --- | --- |
| `bookTicker` | Compare book update ID `u` per symbol and both best prices and sizes. A jump in `u` alone cannot establish a missing quote. A late lower ID cannot roll back the current quote. |
| `trade` | Match copies by trade ID `t` per symbol. Retain distinct trades with identical time, price and size. Verify continuity separately. |
| Incremental `depth` | Join snapshot position to update ranges `[U,u]`. Skip ranges already applied. Extend only with a range covering the next position. Different batches across paths require more evidence than the final ID alone for deduplication. Resynchronize the book on an unresolved gap. |

The [time contract](../architecture/time.md) requires evidence of order and gap detection for decisions on every required event. Reject requests to prove every change from `bookTicker`'s `u` alone. A consumer that only needs the latest best quote can explicitly permit coalescing independent snapshots. Record skipped ranges and the representative event. Increasing the connection count preserves this choice. The SDK examples declare the source alone. Check consumer requirements separately. Restoring current state from a snapshot cannot recover missed historical decisions.

### Recorded trade and depth replay

The [replay case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_recovery.json) treats [trades and depth](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md) separately within one source session and symbol. Each row holds connection, generation, receive and check times in µs and a message. Row order is check order. Receive times may go backwards. This provides neither a live subscription nor every-event continuity.

- Retain the first valid print in check order. Distinct trade IDs survive even with equal trade time, price, quantity and maker side. Conflicting economic content for one ID identifies the original position and quarantines the tape.
- Join snapshots to buffered ranges. Request another initial snapshot if its ID precedes the start of the first pending range. Use the first valid buffered range covering the next position. Price quantities are absolute and zero removes a level. Depth outside the snapshot is unknown. Compare identical ranges after normalizing decimal spelling and price order. Keep distinct ranges with the same end as separate evidence. Skip covered ranges.
- Hold decisions at a gap. Late bridges retain the original reception evidence. A gap skipped by a new snapshot does not count as recovered events. Overflow or a crossed book requires a new snapshot covering the affected position. Repeated overflows before recovery retain the highest affected position. Later snapshots alone cannot lift a conflict on the same tape.

### M13 isolated comparison

[Independent inputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/network_channels.json) are synthetic messages. This check preserves the existing SDK subscription and grants no market data or order permissions.

- **Binance Spot** · Pair JSON `bookTicker` and [SBE best bid/ask](https://github.com/binance/binance-spot-api-docs/blob/master/sbe-market-data-streams.md) updates by `u` and `bookUpdateId` within the same source session and symbol. Apply the separate price and quantity exponents exactly for message 10001 in [schema 1 version 0](https://github.com/binance/binance-spot-api-docs/blob/master/sbe/schemas/stream_1_0.xml). Both prices and sizes must agree for a matching ID. Retain SBE source time separately. Congestion may suppress intermediate updates. Count receive-time ties, one-sided events and conflicts separately.
- **Predict** · Both [top](https://dev.predict.fun/websocket/topics/top-of-book) and [full](https://dev.predict.fun/websocket/topics/order-book) books may combine nearby changes. Comparing two states of the same market at a common decision cut cannot create a shared event ID. The top lacks source time and depth. Neither `updateTimestampMs` nor `version` in the full book establishes a continuous sequence. Distinguish size-only changes, deeper levels and pending settlement sizes. Check current subscription, read access, book, [market state](https://dev.predict.fun/concepts/markets) and [trading state](https://dev.predict.fun/websocket/topics/trading-status) separately. Compare a simulated new order requiring immediate matching only when current evidence for both states allows it.
- **Comparison rule** · Replay each input independently in order. The example tests whether best bid size meets a minimum, starting false. Mark simulated new on a rising edge and cancel on a falling edge. Report the first differing observation, signal and command separately, counting selected positions from one. An alternative cannot extend baseline freshness or trigger an additional decision. After a gap, conflict or access loss, recheck the baseline generation, access, required coverage and freshness.

## Sharing and failure recovery

Share a receiver only when [reuse conditions](../architecture/computation.md), subscription and reception settings, and each consumer's permissions, order and deadlines agree. Track application positions and queue bounds independently. A slow or revoked consumer cannot cause another consumer to miss required inputs or gain access. Release a shared subscription when its last consumer leaves. Keep unrelated markets off a global queue.

| Event | Observable result |
| --- | --- |
| Partial disconnect | Report the shortfall. Continue if remaining paths meet continuity and freshness requirements. Reconnect within venue limits and switch when the new generation is ready. Discard messages from retired generations. |
| Total disconnect, required gap, buffer overflow or changed source session | Hold from the affected position. Block new exposure and retain permitted risk reduction and reconciliation. Recover using verified history or a sufficient snapshot and subsequent sequence for the contract. |
| Stop after selection or restart after application | Reconcile selection records, each consumer's committed position, content fingerprints, outstanding ranges and original expiry. Resume only unapplied inputs under the [history handoff](../architecture/time.md) rules. Return `recovery_required` and the affected range on insufficient evidence. |

See [logical subscriptions and physical connections](../architecture/network.md) for fixed and exploratory plans, overlap budgets and send boundaries.

## Replay and latency evaluation

For strategy replay, retain event identity and content, source time when available, selected connection and generation, receipt, selection and application times and positions, clock reference, plan and policy versions, gaps and recovery. Preserve each consumer's cut, timers, decision completion and dispatch checks. Replay recorded selections without racing the copies again. The [independent example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_data.json) uses a synthetic source with contiguous sequence numbers. Only two of eight copies reach application.

| Event | Earliest receipt | Selected copy's receipt | Selection | Application |
| --- | --- | --- | --- | --- |
| Q41 | Path 1, 98μs | Path 2, 100μs | 101μs | 103μs |
| Q42 | Path 3, 100μs | Path 3, 100μs | 102μs | 107μs |

Path 1 only finishes validating Q41 at 105μs. Of the two copies validated at 101μs the owner processes path 2 first. Q42 triggers a separate decision despite matching prices and selected receipt times. Its 50μs lifetime expires at 150μs even after restart.

1. **Receipt gain** · Capture raw messages per connection for comparisons. Preselect a reference connection and subsets of 1, 2, 4 and 8 paths on one host. For the same event subtract the earliest valid receipt and the selected copy's receipt separately from the reference receipt. For Q41 relative to path 1 the gains are 0μs and −2μs. Report the common event denominator, unmatched events, selection share by path and disconnects. This comparison alone cannot measure CPU cost by connection count.
2. **Processing cost** · Repeat with the same strategy and captured inputs per path, varying the number of paths actually processed. Cover normal traffic, bursts and disconnections. Specify host, cores, symbol placement, input rate, window and run order. Isolate the effects of sharding, sharing and quality-based connection replacement.
3. **Verdict** · Measure selection, application, decisions and recording dispatch from a common reference point as well as individual stage costs. Follow the [load evaluation](../verification/replay.md) for p50, p99 and p99.9 where sample sizes permit. Include logging and instrumentation, deadline misses, missing and duplicate required events, backlog, recovery, CPU and traffic. Publish regressions and untested conditions. Send no live orders.
