# Collect and analyze quotes with two DAG submissions

Concept ID: `CONTRACT-FIRST-RUN`

The **first-run design goal** is to discover a published quote stream in another DAG and compute continuously across stored history and new quotes. The two blocks are pseudocode for each of the [Python and Rust SDKs](../architecture/sdk.md). The actual APIs and end-to-end runs in both languages remain unverified.

After installation the default example automatically prepares services and QuestDB in [pseudo-distributed mode](../architecture/architecture.md). It supplies a sample feed, tick units, a schema and an isolated `research` world. No separately managed services, trading credentials or strategy rewrite are required. Limit grants to reading, publishing, storing and analyzing sample data. Block real orders and live promotion. Both submissions follow the [common request rules](core_loop.md).

## 1. Submit the collection DAG

```text
quotes = MarketStream(source="demo", instrument="BTC")
feed = quotes.publish(tags=["demo", "quote"], storage=QuestDB())
runtime.submit(feed, world="research")
```

Validate sample quotes, publish one stream and record it in QuestDB. Use the first request ID to inspect stream identity and version, tags and units, sample rows, the last published position, the contiguous readable position and any gaps. Show the difference between positions if storage lags after acceptance. If storage is unavailable, show what is pending and how to recover. The runtime must not silently switch to memory storage.

## 2. Submit the analysis DAG

```text
source = TagQuery(tags=["demo", "quote"], match="all", expect="one", membership="fixed")
spread = source.ask - source.bid
analysis = observe(spread, mean(spread, last=3))
runtime.submit(analysis, world="research")
```

[TagQuery](../architecture/computation.md) pins one readable stream matching both tags. Wait on zero matches and ask the user to narrow the selection if several match. The user supplies no queue address or table name. Results show the selected stream's link to the collection DAG, the [history-to-live boundary](../architecture/time.md), window readiness, spread per quote and the mean over the last 3 quotes. Do not reconnect to the upstream source. The first two quotes have spreads while the mean is still warming up.

To give readers time, the guided feed saves the first segment and waits for the subscriber to be ready. It redelivers the retained overlap from the resume position and sends the remaining samples automatically. This pause belongs to the guided example. Test handoff with uninterrupted ingestion on continuous feeds.

## Fixture for judging the first result

Use one session with `i = 1…20`, timestamps 50ms apart, bid 100 ticks and ask `101 + ((i − 1) mod 5)` ticks. The numbers are source sequence numbers in this fixture. Identical prices can represent distinct events.

| Observation | Expected result |
| --- | --- |
| In a storage delay variant, 13 is visible but 12 is missing | Maximum 13, contiguous position 11. Backfilling 12 makes the stream ready through 13. |
| History 1–13 and subscription 12–20 | Apply the identical copies of 12 and 13 once each. 13 + 9 − 2 = 20 events. |
| Analysis | 20 spreads, 18 means. The mean over 12, 13 and 14 is 3 ticks. Positions 5, 10, 15 and 20 have spreads of at least 5 ticks. |
| Failure variants | Receiving 15 without 14 holds progress at 13. A different payload for 13 records a conflict. Neither counts as success. |

Never fill a gap from another user's sample or run. Results must be retrievable by run ID. [Replay verification](../verification/replay.md) covers request retries, restart and comparisons between modes. These two submissions check publishing, storage, discovery, reuse and incremental computation. Verify automatic elimination of duplicate work with an [additional consumer](../architecture/placement.md) and orders and fills with [strategy B1](../architecture/sdk.md).
