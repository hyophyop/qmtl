# Required strategy features and their first use

While [authoring a strategy](../contracts/strategy_authoring.md), use `explain(maker)["required_features"]` in Python or `maker.explain()["required_features"]` in Rust to inspect [the first use of each feature](../architecture/sdk.md). Check connection, world access, input availability, operation builds and actual acceptance separately.

## How edits change locations

The `mixed` declaration in the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/feature_sites.json) updates two private states and includes an operation on an unselected output branch. Both SDKs reported the following list.

| Feature | First use |
| --- | --- |
| `strategy@3` | `/ir` |
| `strategy-reactions@1` | `/decision/output/2/1` |
| `operations@1` | `/decision/updates/1/2/1` |
| `strategy-call-sharing@1` | `/decision/share_calls` |
| `strategy-bar-age@1` | `/decision/updates/0/2/1` |

An empty buy output removes only the fill reaction. Keeping the original output, disabling sharing and making both updates constant moved the first call to `/decision/output/2/2/2`. History dropped from two bars to zero. Reversing the port and state arrays produced the same canonical explanation. Using `is_fill` and `op` as state names alone required neither feature.

## Before world submission

[Installed checks](https://github.com/hyophyop/qmtl/blob/next/scripts/feature_sites_checks.py) preserved nine declarations including templates, paired markets and a handler across languages. Python covered all 64 combinations of six features for inspection and submission in every example. When both reactions and operations were absent, reactions came first. When review and version 3 were both absent, the review failed first. After a failed attempt with an existing ID, the original receipt remained accessible.

Each language rejected eight requests through each of its synchronous and asynchronous interfaces. All 32 messages observed on the isolated local test server were handshakes. HTTP bodies totaled 480B sent and 9,356B received. No new references, calls, submissions or simulated commands appeared. From process launch through result comparison, Python took 113.4–123.0ms synchronous and 115.0–122.7ms asynchronous. Rust took 7.5–8.8ms and 7.2–8.2ms respectively. With full support all four paths obtained the same receipt for one request.

## Cost of inspection and reproduction

Each row in the [measurements](https://github.com/hyophyop/qmtl/tree/next/verification/m25-feature-sites) compares the initial implementation with a revision. `first` combined history and feature inspection in Python, reduced copying in Rust and avoided unnecessary path construction in both. `bounded` checked malformed inputs and depth. `leaves` reused immutable expressions with no user data. `confirm` repeated the comparison after adding cost recording to installed checks.

| Comparison | p50 / p95 / p99 (µs) | Maximum (ms) | Total (ms) |
| --- | --- | --- | --- |
| first · Python | 279.0 / 328.1 / 429.4 → 262.6 / 309.5 / 421.6 | 19.852 → 6.756 | 2359.3 → 2219.6 |
| first · Rust | 63.6 / 70.0 / 110.5 → 46.9 / 49.6 / 58.7 | 7.856 → 0.194 | 546.1 → 387.8 |
| bounded · Python | 278.5 / 305.0 / 422.6 → 260.3 / 287.8 / 445.4 | 46.925 → 2.713 | 2402.0 → 2204.2 |
| bounded · Rust | 63.2 / 67.3 / 88.3 → 47.4 / 51.4 / 64.2 | 7.700 → 0.398 | 534.9 → 396.0 |
| leaves · Python | 280.0 / 339.7 / 2085.1 → 229.0 / 258.5 / 416.9 | 64.891 → 70.239 | 3292.4 → 2149.5 |
| leaves · Rust | 64.0 / 68.9 / 101.8 → 47.9 / 53.2 / 131.2 | 3.469 → 3.453 | 554.8 → 425.8 |
| confirm · Python | 279.7 / 353.0 / 452.3 → 230.5 / 259.0 / 408.6 | 11.663 → 2.586 | 2421.0 → 1942.7 |
| confirm · Rust | 63.8 / 68.5 / 86.5 → 47.3 / 50.2 / 57.6 | 0.240 → 0.593 | 529.2 → 393.5 |

On macOS 26.5.2 arm64 with Python 3.11.18 and Rust 1.100.1, four interleaved rounds each included 64 warmups followed by 2,048 samples. Each sample read three declarations, serialized feature lists from their explanations, checked expected outputs and flushed the log. Input→output sizes were 548→214B, 243→22B and 1,388→214B, totaling 21,536,768B per revision. Runs overlapped local CI. Median and total time fell in all four comparisons. Python p99 rose in `bounded` and Rust p99 rose in `leaves`. The final Rust maximum also rose. External measurements and actual orders were omitted. Live latency and deadline compliance remain unassessed.

```sh
for candidate in 31238999bc4d1ce4e83802d2c6dba30af406e055 796496d36fb6a0da3a8eb2b3ad03adff784ae759 e1f0e461ab2513aa761884612e21d8f785b88aaf 4032747ac15bd1b6add32cfb8a137e55e1ba5cc9
do
  bash scripts/compare_event_edits.sh f19edf0b86fd14b0b3a02b494637b12b61b98c98 "$candidate" features
done
```
