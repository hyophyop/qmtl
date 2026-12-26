# M8 account valuation and recovery

We revisited [valuation and recovery](../roadmap.md#m8) after the [M6 review flow](campaign.md) and [M7 installation tests](product.md). These are research and recording examples. No real orders were sent.

## What we checked again

- [Account valuation](../contracts/core_loop.md) · B stops after recording O8 and F8 arrives late. The same cash and inventory used to give NAV of 100,780 or 101,180 depending on which slot resumed last. We reversed only the order of resuming A and B, preserving actual order and fill sequences. Both modes used Q60 at 950ms from the [independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/campaign_consistency.json). NAV was 100,780 with a flat price, 101,180 with a rise and 100,380 with a fall. Each order gave cash 99,180, inventory 4 and cost 20. The uninterrupted rising case also gave 101,180. Incompatible sources or conflicting time or prices at a position hold valuation while preserving obligations and stop paths.
- Receipt and application · Q41 or Q40 after Q41, Q42 leaves the received range ending at 41 or 40 respectively. Application and the sharing candidate stay at 42. The installed Python and Rust SDKs exercise a replay of Q41 and the rising case through queries and traces in both modes. Service tests exercise other prices and fault injection.
- [First analysis](../contracts/first_run.md) · Omitting [applied result](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/application_checkpoint.json) 12 or 20 or altering 15 left the acknowledgement at zero. Tests distinguish interrupted confirmation after commit, missing or changed ranges and renumbering across submission retries, lookup, resume, trace and restart. After restoration, all 20 applications were acknowledged with 18 averages. During a temporary source outage, ordinary reads can validate only local completion evidence. Trace again after recovery to check against the full source.
- Stops and operator authority · A strategy stop followed by an account stop including A again still shows unacknowledged B. Omitting a later target, approval transition or receipt cannot create success or authority. Tests exercise recovery for the affected scope, stopping another account and late notices for existing orders.

## Existing project upgrade

We compared the [service upgrade procedure](services.md) and [expected results](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operator_upgrade.json) with the [observed record](https://github.com/hyophyop/qmtl/blob/next/verification/m8-consistency/from-M7.json). We interrupted migration of the World, Events, DAG and Gateway journals created by M7 at 8/8/7/7, then recovered to 8/8/8/8. Both attempts to resume with M7 returned `configuration_mismatch`. On this host the interruption took 2.475s and the recovery trial took 3.028s, each measured once with service startup.

Replaying the original approval for A and stop for B gave identical responses. The old records granted no new execution authority. After stopping A and applying B’s late fill we observed zero additional orders, one outstanding reservation, cash 99,590, inventory 3, cost 10 and NAV 100,790. Missing members or conflicting approval limits or expiry left the affected World at version 7. We restored the original and resumed with the same new version. Simultaneous loss of originals and proofs, physical media failure and concurrent multi-host upgrades were outside this test.

## Query costs in two modes

The [raw comparisons](https://github.com/hyophyop/qmtl/tree/next/verification/m8-consistency) use `m7` at fc497900, `checked` with extra checks at 0a0af6f7 and `candidate` at eb0b7c61. The last build reuses verified data within a single account read and batches sharing decisions for readers. It also strengthened revalidation, so the difference cannot be attributed to a single optimization.

On an Apple M1 Max with 32 GB, macOS 26.5.2 arm64, Python 3.11.18, GHC 9.14.1 and QuestDB 9.4.3, three deployments ran concurrently per mode with one warm-up each. We repeated all six build orders four times. For the completed 20-event analysis and a two-slot account, each block had four lookup, resume and trace cycles (12 calls) and eight already available lookups processed serially. A monotonic clock covered client call entry through full response, including service logging, diagnostics and loopback requests. Recomputing serialized sizes, verification and compression took place outside calls. The one-minute load averages ranged from 14.66 to 16.23 and 13.80 to 17.37 in mode order.

Times are in ms. Each single-call sample contains 288 calls. Each eight-call sample contains 24 intervals from the first call to the last return. `campaign` covers the account and `analysis` covers the first analysis. The eight calls represent work waiting at the client. They establish neither concurrent server load nor maximum throughput.

| Mode | Work | Build | Single p50 | p99 | Max | Eight p50 | Eight max |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| pseudo-distributed | campaign | m7 | 9.078 | 16.624 | 18.186 | 72.615 | 86.506 |
| pseudo-distributed | campaign | checked | 9.178 | 16.777 | 19.563 | 74.221 | 89.963 |
| pseudo-distributed | campaign | candidate | 7.158 | 13.057 | 14.372 | 53.091 | 61.080 |
| pseudo-distributed | analysis | m7 | 2.962 | 7.675 | 14.894 | 19.649 | 25.988 |
| pseudo-distributed | analysis | checked | 3.564 | 8.584 | 10.372 | 24.156 | 71.937 |
| pseudo-distributed | analysis | candidate | 3.612 | 9.079 | 13.446 | 24.050 | 37.292 |
| distributed | campaign | m7 | 9.876 | 27.795 | 34.970 | 79.528 | 360.262 |
| distributed | campaign | checked | 10.002 | 25.394 | 51.134 | 81.754 | 192.508 |
| distributed | campaign | candidate | 7.888 | 22.174 | 30.225 | 63.600 | 97.947 |
| distributed | analysis | m7 | 3.769 | 17.694 | 19.975 | 22.515 | 56.395 |
| distributed | analysis | checked | 4.726 | 23.036 | 48.202 | 29.083 | 108.429 |
| distributed | analysis | candidate | 4.709 | 15.814 | 70.082 | 25.908 | 79.728 |

Account call medians fell 21% and 20% from M7. Block medians fell in 23 and 22 of 24 pairs, with eight-call drains improving in 24 and 23 pairs. Analysis medians grew by 0.65ms and 0.94ms. The `first` capture preserved a 235.981ms distributed eight-call account sample at 546d0870 before the final checks. The `cost` capture included a 360.262ms M7 sample and a 70.082ms candidate analysis call. We kept the populations separate. Cause isolation and dispatch deadlines belong to [M9](../roadmap.md#m9).

- For one reader, checking calculation and private state went from two kernel exchanges totaling 1,739 bytes including newlines to one totaling 949. Ordinary lookup and resume of a completed analysis add one Events checkpoint call (102+44 bytes). Trace uses existing history. Separate calls on identical inputs verified private volumes.
- Total client request and success JSON bytes for account lookup, resume and trace rose from 20,872/20,874/21,155 to 21,015/21,017/21,298. Each distributed body pair is seven bytes smaller. Analysis stayed at 1,844/1,845/8,380 bytes. These totals exclude transport headers, TLS and storage. They cannot establish installation or cold-start costs, network latency outside the host or deadlines for live orders.

## Reproduction

Recompute both digests and reports from the repository root. Tests also exercise damaged samples and upgrade evidence.

```sh
uv run --locked python -m scripts.consistency_cost verification/m8-consistency/first
uv run --locked python -m scripts.consistency_cost verification/m8-consistency/cost
uv run --locked python -m pytest -q tests/scripts/test_consistency.py
```

For a fresh run, prepare the full Git history and [services](services.md), then use the three builds in a fresh directory. Use absolute paths for service settings and the JAR. Timing varies across runs.

```sh
t="$(mktemp -d)"
git worktree add --detach "$t/m7" fc497900a21e7e6b2b736f8ee44f324ef6ab45ac
git worktree add --detach "$t/checked" 0a0af6f7235c4493f3132626271b81a73727701d
git worktree add --detach "$t/current" eb0b7c61e7a625a37876c1de70cbeccdf5ffabf1
for tree in "$t/m7" "$t/checked" "$t/current"; do
  (cd "$tree" && cabal build exe:qmtl-kernel)
done
(
  cd "$t/current" || exit 1
  export PYTHONPATH="$PWD/python"
  export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
  uv run --locked python -m scripts.upgrade_trial --from-stage M7 > "$t/upgrade.json"
  uv run --locked python -m scripts.consistency_cost "$t/compare" --capture "$t/m7" "$t/checked"
)
```

Run `bash scripts/run_ci_local.sh` on the current branch for the full suite including both SDK installations and regressions. Check merges and remaining issues separately in the [integration history](progress.md).
