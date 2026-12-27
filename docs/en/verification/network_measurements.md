# M11 evidence and costs across physical paths

**The trials do not support recording every simulated command within 5ms.** In [M10 recordings](receiver.md) the command journal often accounts for the first deadline crossing at normal load. With simultaneous input, waiting to apply a quote can consume the budget first. We measured the two separately. Optional techniques remain off by default.

## Recovery boundaries

- [Subscriptions in the two SDKs](../contracts/market_data.md) separate logical graphs from requested plans. Changing replicas or groups under one request ID conflicts. The receiver charges a project attempt and allocates its generation in one transaction. Earlier logs establish a generation floor from selected quotes and interruption evidence. A failed allocation rolls back the charge. Closing connections occupy capacity until termination.
- In the [shared receiver test](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_market_host.py), A lost access after 41 and B processed 42. A late 43 from the old generation of connection 2 was ignored. Processing stopped after selecting 43 on generation 2. Only B applied 43 at 151μs. Source session S, receipt at 118μs and expiry at 168μs survived. Replay reads the actual selection. Path reselection is a separate trial.
- In the [recording executor](dispatch.md), `Journal.read().issued` links the key, fingerprint, owner epoch, order and reservations of a routed issuance to plan, pool, connection, generation, stream and attempt. Consumption and evidence share a commit. Older records leave unknown paths absent. In the [independent case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/network_paths.json), retrying on a different route cannot renew authority. A late fill for two units applied once leaves three of five units reserved.
- [Replacement checks](../architecture/network.md) count active, opening and closing handles and protected capacity. They preserve fixed targets and recheck versions, budget and freshness before preparing and after the first valid copy. Limits cover supplied aggregate usage or preallocated headroom. Other projects' IP usage is unknown.

## First crossings of 5ms

In each of [three historical runs](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/baseline.json), all 555 required simulated commands arrived late, out of 570 scheduled and 15 unavailable during disconnection. Count each command only at the first crossing. In the final run there were 16 at receipt, 1 at selection, 125 at application start, 0 at decision, 28 at consumer commit, 4 at decision file output, 3 at executor start, 378 at command journal completion and 0 at final file output. The three journal counts were 407, 397 and 378.

For the first normal single-path event of the final run, the decision record completed 4.057ms after scheduled release. The executor started at 4.097ms. The journal took 5.569ms, reaching 9.666ms. The 331-byte file write finished at 9.795ms. These controls attach separate synthetic X accounts to available indices divisible by 20 from reader A. They contain no exchange acknowledgements.

## Cost of detailed instrumentation

[Protocol](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/protocol.json) and [checked results](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/probe.json) · `08857759`, 2026-12-27 06:48:58–06:53:03 UTC, Darwin 25.5.0 arm64, 10 logical CPUs, Python 3.11.18, SQLite 3.55.0. Each load ran three times per setting in varying order, one fresh process per run. Worker spans were optional and common logs remained on. All 117 required commands in each setting missed the deadline.

| Load and path count | Required commands | Command file p99 plain → detailed ms | Detailed selection writer wait p99 ms | Detailed pre-issue SQLite commit p50 ms |
| --- | ---: | ---: | ---: | ---: |
| Normal 4 | 30 | 19.983 → 17.912 | 0.028 | 6.259 |
| Burst 4 | 21 | 33.146 → 33.713 | 1.901 | 5.408 |
| Burst 4 shared by A and B | 21 | 37.860 → 38.761 | 6.953 | 5.611 |
| Hotspot 4 | 21 | 31.906 → 32.823 | 1.035 | 5.604 |
| Disconnect 1 | 24 | 21.413 → 18.740 | 0.012 | 6.071 |

In normal four-path runs the journal accounted for 21 first misses with common logs and 24 with worker spans. Of those 24, 12 first crossed during SQLite commit and 7 in the kernel exchange. The latter's median was 0.609ms. In the shared burst, adding probes coincided with 96.618ms more total CPU over three runs and 42 additional late decision records. Order and host load also vary. Percentiles from different commands cannot be added.

## One change at a time

[Registered comparisons](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/adoption.json) · On `7fcc6248`, five loads × ten configurations × three repetitions each ran in a fresh process. Unlike the earlier probe, every configuration here recorded a physical attempt with each command. Reception retained WAL/FULL. Issuance retained WAL/FULL with `fullfsync`.

- `off` has no optional workers, queues or sampling. `direct` serializes the same stored columns without a temporary named mapping. There is no observe-only setting for changing the encoding operation itself.
- `ready-observe` counts up to four already submitted writes when the writer is free, committing individually. `ready` commits that group in one transaction without waiting for additional work. Each consumer has its own position and rollback scope. Application still commits separately after selection.
- `workers-observe` computes the assignment. `workers` partitions independent synthetic accounts across two workers. An account's ledger and dispatch remain with its assigned worker.
- `all` and three pairwise combinations are each compared to configurations with one technique removed. In the [results](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/candidates.json), `pairs` includes gains and first regressions matched by repetition, event and reader. Each `us` pair gives p50 and p99. `record` ends at decision file output and `write` at simulated command file output. `stage_us` gives individual durations.

The same host ran the trials serially on 2026-12-27 from 06:57:13 to 07:17:51 UTC. Other development and checks shared the machine. No CPU was dedicated. Each configuration had 2,880 scheduled observations, 75 unavailable and 2,805 required. There were no omissions, repetitions, expiries or remaining backlog. Each wrote 117 simulated commands once each. All missed 5ms.

| Configuration | Late decisions | Late decision records | Queue wait violations | Total CPU including setup and close ms |
| --- | ---: | ---: | ---: | ---: |
| off | 1,192 | 1,340 | 589 | 9,646.9 |
| direct | 1,191 | 1,326 | 599 | 9,908.6 |
| ready-observe | 1,180 | 1,343 | 536 | 9,784.2 |
| ready | 1,176 | 1,298 | 514 | 9,624.7 |
| workers-observe | 1,130 | 1,275 | 552 | 9,511.5 |
| workers | 1,164 | 1,301 | 506 | 9,546.5 |
| ready-workers | 1,190 | 1,312 | 636 | 9,931.9 |
| direct-workers | 1,130 | 1,259 | 542 | 9,690.7 |
| direct-ready | 1,174 | 1,301 | 569 | 9,744.7 |
| all | 1,159 | 1,275 | 602 | 9,920.9 |

In the shared burst, `ready-observe` and `ready` made 792 and 566 writer commits. Decision file p99 fell from 31.881 to 25.721 to 22.769ms across `off → ready-observe → ready`. Simulated command p99 moved from 36.629 to 36.583 to 38.765ms. Comparing off and apply, A's late records increased from 271 to 277 and B stayed at 281. In normal four-path runs `workers` reduced late records from 154 to 100 but raised command p99 from 18.471 to 23.519ms.

- **Resources** · Consumer queues peaked at 78 events and ready writers at five waiters. There were no burst recovery budget violations. With `ready-workers` the longest application wait was 113.659ms. The burst prefix took up to 13.512ms beyond the return to normal pacing. CPU includes kernel child processes. Parent RSS including source reading peaked at 232,308,736 bytes. Each configuration processed 1,166,241 frame bytes, 617,856 market ledger body bytes, 111,111 decision bytes and 38,727 command bytes. Physical WAL and file-system writes were unmeasured. Replay used no external connections, queries or orders.
- **Allocations** · An [isolated encoding comparison](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/encoding.json) repeated a synthetic selection and decision 10,000 times per window for six windows. `direct` avoided two named mappings (544 shallow bytes). Both produced identical 108-byte storage payloads. Median CPU per pair fell from 5,103 to 4,246ns. Separately traced peak memory fell from 2,887 to 2,511 bytes. These are narrow measurements of the encoder only.
- **Adoption** · The [decision rule](network_cost.md) checks deadlines, recovery, reconciliation and limits first. For eligible pairs it considers the minimum whole-CPU saving over three windows for a one-window horizon, counting setup once. For all tested loads the baseline and alternatives failed together, resulting in `hold`. Withhold new actions requiring that deadline. Research replay and reconciliation of existing obligations can continue.

## Interruption and rollback

[Recovery evidence](https://github.com/hyophyop/qmtl/blob/next/verification/m11-network/recovery.json) · On `e18e4b22` each of ten configurations exited a child after committing selection for two readers, after committing application, or after one account consumed authority before its first byte. Grouping used two already ready writes. Recovery reopened the journals with optional changes off.

A pending selection applied once at 123μs. An existing decision retained its original 103μs. Both expired at 150μs. Before consumption a separate synthetic input wrote 331 bytes once. After consumption a new generation still wrote zero bytes and retained four units pending reconciliation. The other account issued nothing. Across 30 cases preparation through confirmed exit took 284–401ms. Reopening and verification then took 162–190ms including test processes and file checks. Host loss, power failure and production recovery time are unverified.

## Verify and repeat

Use the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md) to check fingerprints, inputs, order, deadlines and costs in the [preserved observations](https://github.com/hyophyop/qmtl/tree/next/verification/m11-network). Tests also interrupt live local processes on the current revision.

```bash
cabal build all
export PYTHONPATH="$PWD/python"
export QMTL_KERNEL="$(cabal list-bin exe:qmtl-kernel)"
uv run --locked python -m scripts.network_baseline
uv run --locked python -m scripts.network_report
uv run --locked python -m scripts.network_adoption
uv run --locked python -m scripts.network_recovery
uv run --locked python -m scripts.network_encoding
uv run --locked python -m pytest -p no:cacheprovider -W error tests/test_network_contract.py tests/scripts/test_network_*.py tests/runtime/test_network_recovery.py tests/runtime/test_dispatch_path.py tests/runtime/test_market_host.py tests/runtime/test_path_policy.py
```

Run the following separately on a clean checkout. Even with the same events, timing depends on hardware and concurrent load. Each original revision appears under `version`. Keep new measurements separate from the recorded expectations.

```bash
trial_dir="$(mktemp -d)"
uv run --locked python -m scripts.network_probe --out "$trial_dir/probe.json.gz"
uv run --locked python -m scripts.network_report --write --folder "$trial_dir"
uv run --locked python -m scripts.network_probe --options --out "$trial_dir/candidates.json.gz"
uv run --locked python -m scripts.network_adoption --write --folder "$trial_dir"
uv run --locked python -m scripts.network_recovery --out "$trial_dir/recovery.json"
uv run --locked python -m scripts.network_encoding --out "$trial_dir/encoding.json"
```
