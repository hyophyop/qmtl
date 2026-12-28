# Strategy state in ticks and lots

Round-tripped the [authoring example](../contracts/strategy_authoring.md) and [independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/amount_state.json) with installed Python and Rust. Both `event_rules` examples build the declaration with `amount_state` and change one assignment with `edit_amount`.

## First difference

- The first bid was 4 ticks. Despite a current bid of 5, row 2 requested O8 using the previous 4 ticks and 2 lots. A fill left one lot on row 3 and the strategy requested C9. The cancel acknowledgement came on row 6. Expiry on row 7 reset only three slots. O10 and C11 followed on rows 10 and 11.
- Editing `trail` to add one tick to the previous `last` changed the first stored value from 0 to 1 tick on row 1. Eight comparisons across four paths and both directions found no difference in decisions, commands or event order across 13 rows. Fills and cancel acknowledgements were input events. Simulated commands made no real submissions.
- An assignment without enough history kept its 7-tick seed. Adding the previous price to the maximum overflowed on row 2. Both languages refused ten invalid declarations. All four paths withheld requests from a peer lacking the new feature.

## Interruption and recovery

Stopped after the first command and first expiry on rows 2 and 7 and restarted the DAG service. Four recoveries across the two directions matched the original receipt, all pre-stop rows, all 13 final rows and four simulated commands. Repeated reads added no states or commands.

We changed a unit or version on an intermediate row and recomputed the fingerprint of the full recording. The read stopped at `recovery_required` without disclosing the bad state or adding commands. Another subject using the same request name could not read the values. These checks cover units, versions, unchanged values at a stable version and agreement with the final state. Resumption separately recomputes the strategy.

## Cost and reproduction

[Paired records](https://github.com/hyophyop/qmtl/tree/next/verification/m33-amount-state) use `cut` for verifying the final state with evidence from a single read. The `done` revision also reuses stored row and command bytes on write. The baseline `checked` already validates intermediate states. Reads and recovery still independently re-encode the whole recording.

On Darwin 25.5.0 arm64 with Python 3.11.18, the same Haskell kernel received 13 mixed events or 96 quotes. Each row covers 512 alternating pairs. The `ba` and `cpu1` rounds started in reverse order. Timing covers creation of in-memory SQLite through simulation, comparison, inspection of both tables, log writes and flushing. Both tables and all results apart from two timestamps matched every time. Rounds marked `cpu` measure Python process CPU separately, excluding waits and the kernel process. The rest use elapsed time. Times are in ms.

| Round | Events | p50 / p95 / p99 | Maximum | Total | Median paired difference |
| --- | --- | --- | --- | --- | --- |
| cut33p1 | 13 | 5.122 / 72.075 / 148.959 → 5.528 / 79.255 / 147.186 | 346.742→274.786 | 7490.906→7664.987 | 0.006 |
| cut33p1 | 96 | 40.208 / 155.556 / 216.196 → 32.620 / 142.939 / 183.210 | 313.694→243.015 | 30307.692→25886.619 | -2.327 |
| cut33cpu1 | 13 | 2.442 / 4.912 / 5.381 → 2.250 / 4.551 / 4.990 | 6.076→5.522 | 1428.136→1307.149 | -0.174 |
| cut33cpu1 | 96 | 11.931 / 17.015 / 19.199 → 10.795 / 15.504 / 19.189 | 21.653→22.683 | 6486.157→5802.111 | -1.290 |
| done33ab | 13 | 3.742 / 21.428 / 73.211 → 3.402 / 29.220 / 86.837 | 136.175→108.302 | 3658.582→3762.484 | -0.294 |
| done33ab | 96 | 33.555 / 142.687 / 177.885 → 23.380 / 107.650 / 147.955 | 238.553→174.245 | 26234.032→18903.498 | -4.680 |
| done33ba | 13 | 5.355 / 43.815 / 91.130 → 4.846 / 47.059 / 90.118 | 129.578→128.729 | 5342.017→5397.233 | -0.121 |
| done33ba | 96 | 32.512 / 104.582 / 163.312 → 23.687 / 80.849 / 131.523 | 301.658→220.940 | 22609.327→17271.647 | -5.414 |
| done33cpu | 13 | 2.461 / 4.687 / 5.301 → 2.236 / 4.277 / 4.600 | 5.640→5.379 | 1395.993→1281.981 | -0.230 |
| done33cpu | 96 | 11.765 / 17.308 / 19.825 → 9.521 / 14.198 / 17.794 | 21.898→22.723 | 6335.564→5193.745 | -2.075 |

Per-run bytes, calls and writes matched across all revisions. The recorder sends to and receives from the kernel.

| Events | Sent B | Received B | Result B | Stored rows B | World calls | SQLite changes | Simulated commands |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 13 | 2981 | 8100 | 7870 | 5972 | 3 | 20 | 4 |
| 96 | 10806 | 54319 | 56187 | 52067 | 3 | 194 | 95 |

For 96 rows elapsed p50 and p99 fell in both rounds on the final revision. For 13 rows p95 rose in both. Other builds and tests ran concurrently. Persistent disk, HTTP, installed client startup and external measurements are outside the test.

```sh
typed=c27e3a8effcbbe189d8394a854f49abde4ca8e3b
checked=b2126d2f795519095f295b000d49873b79cf663c
bound=af5794321326bf7e1a9021dd1efe0afaf1fe10f1
stored=bd952c20fe4143d823bc46625d91a69b15f444cf
git diff --stat "$typed" "$checked"
cabal build exe:qmtl-kernel
bash scripts/compare_amount_state.sh "$checked" "$bound"
bash scripts/compare_amount_state.sh "$checked" "$bound" --clock python_cpu --reverse
bash scripts/compare_amount_state.sh "$checked" "$stored"
bash scripts/compare_amount_state.sh "$checked" "$stored" --reverse
bash scripts/compare_amount_state.sh "$checked" "$stored" --clock python_cpu
```
