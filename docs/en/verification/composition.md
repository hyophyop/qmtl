# First decision and state recovery for a composed strategy

For [M16](../roadmap.md#m16) we wrote the same strategy in [Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/composition.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/composition.rs). In both SDKs `maker.window(30)` from the [authoring example](../contracts/strategy_authoring.md) matches the direct composition. Restoring 60 bars reuses the original B graph and request. Changing the window changes the required input and graph.

## First difference

| Input order in `day1@7` | 41 | 41 again | 42 | 43 | 44 | 45 |
| --- | --- | --- | --: | --: | --: | --- |
| 60 bars, range 13 ticks | Empty | Duplicate | Empty | Empty | Empty | Empty |
| 30 bars, range 12 ticks | Bid | Duplicate | Bid | Empty | Bid | Bid |
| 30 bars, previously eligible | Empty | Duplicate | Bid | Empty | Empty | Bid |
| Next `previous` for the last rule | True | True | True | False | True | True |
| State version | 1 | 1 | 2 | 3 | 4 | 5 |

- In `gap@7` an expression needing the missing close at −1,740,000ms is unavailable. It requests no withdrawal. An empty full set does. The inactive branch needs no observations. The other operand of `&` is still required when the first operand is false. Independently available writes survive.
- The last rule records a new command at 42 and a cancellation request at 43. The bid at 45 requires reconciliation of the prior command and creates no new order. There are zero fills here. Compare `hypothetical` in evaluation to `orders` in recording simulation.
- We checked both accepted corrections and minute boundaries. Swapping a new quote and a clock advance at expiry changes whether withdrawal occurs. Reference and incremental evaluation also agree row by row in [separate fill, duplicate and expiry cases](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_composition.py).

## Files and committed state

Check `strategy@3` before sending a [recording declaration](../architecture/sdk.md). Read bytes from `export()` using `read_strategy(payload)` in Python or `Strategy::read(&payload)?` in Rust. `Program.read` accepts version 3 only. Both SDKs can import version 2 A, B, B1 and M. M16 checked `expand()` for B and B1. [M19](event_rules.md) also expands A and M and allows editing an observed-signal filter in version 2. Expanding this filter to version 3 is refused at `filter`. The twelve [independent negative cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/composition.json) compare code and site even on inactive branches.

In the [package test](https://github.com/hyophyop/qmtl/blob/next/scripts/composition_checks.py) B, the 30-bar rule and the rule with prior state take 302, 540 and 813 bytes respectively. Compare the declarations and graphs exchanged in both directions. Terminate and restart the owning service just after 41. Look up the original request and explicitly resume it. Resuming again in the other language yields the same result.

- DAG Manager stores a recorded row and its command in one transaction. For an incomplete run it repeats the pure calculation from the beginning, checks the committed prefix and records only the remainder. Calculation and commitment counts are distinct.
- Check the prefix and final state against the program, input, build and run. Test damage, a mismatched version and a final record from another program. The fingerprints detect damage and mixed records. The world checks read authority again.

## Closed bar computation cost

Two local kernels on macOS 26.5.2 arm64, Python 3.11.18 and GHC 9.14.1 each evaluated 96 quotes from one minute with the confirmation rule. Seven warm-ups per arm preceded [512 alternating pairs](https://github.com/hyophyop/qmtl/blob/next/scripts/composition_probe.py). Timing covers JSON encoding, the pipe, calculation, decoding, result comparison, clocks and writing and flushing a log. A full test run was concurrent. HTTP, persistence and external feeds were outside this interval.

| Round trip for 96 | p50 | p95 | p99 | Cumulative | Request + reply bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Compute at every reference | 7.493ms | 22.842ms | 40.569ms | 5.097s | 7,160,320 + 22,692,352 |
| Reuse per consumer, minute and length | 4.721ms | 15.990ms | 28.157ms | 3.322s | 7,160,320 + 22,692,352 |

Every output agreed. Incremental execution reuses only demanded ranges within the same run, minute and length and discards them on changes to confirmed bars. `PYTHONPATH=python uv run --locked python -m scripts.composition_probe "$(cabal list-bin exe:qmtl-kernel)"` compares the current reference and incremental implementations. Supply a prior kernel path with `--before`. Both builds in this table used incremental mode. Live deadlines remain unverified.
