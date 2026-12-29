# Consistent stages and completion of accepted runs

We checked the [run progress contract](../contracts/strategy_authoring.md) against [independent responses](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_progress.json). We set `state=accepted`, `stage=reconciled` and `complete=false` in both progress and summary for an accepted run. Both previous SDKs returned success when waiting for reconciliation. Both now reject the response with `invalid_response` when opening a run and when waiting.

## Installed clients

- The `installed` records in the [data](https://github.com/hyophyop/qmtl/tree/next/verification/m35-run-progress) cover synchronous and asynchronous Python and Rust. A local world issued receipts for evaluation, simulation, withdrawal and campaign review. A separate HTTP test server kept the receipts and read grants fixed while varying progress and summary.
- Each path checked run identity, state, stage and completion for 22 valid responses. It rejected 29 contradictory stages and 15 errors in command ownership, lists or counts. Cases separate remaining work after reconciliation, changes to permission after recording, earlier commands retained on stopping and commands attributed to withdrawal itself.
- Each run faced the contradiction again on reopening and waiting for reconciliation, adding eight refusals. Four normal opens and four final reads brought the total to 82 lookups per path. Request and response bodies including one health check took 4,607B and 217,192B. The test server received no modifying requests. No new reference files appeared. Live orders and external measurements were omitted.

## Reading the same run again

Both clients shared one local world on macOS arm64 with Python 3.11.18. `q7` and `window` have six and 96 rows. `review` is a six-row candidate. Both clients used one connection per lookup and the same HTTP totals of 6,942B, 68,322B and 11,829B respectively. We first checked identical receipts and summaries. Wall time included the call, run ID check, logging and flush. The two rounds started in opposite orders. Each round alternated order across pairs after twelve warm-up pairs per interval. One-minute load averages before measurement ranged from 55.6 to 68.0.

`checks` contains two rounds with stage checks and a third that also checked counts. In round three median validation rose by 0.375–0.584µs. We reused the receipt encoder settings and removed generator creation on each nested field comparison. `paired` compares the previous release with this final version.

Validation and handle construction reused the same decoded response for 4,096 pairs. Totals are in ms and other times in µs.

| Round | Input | p50 | p95 | p99 | Maximum | Total |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | q7 | 40.583→38.583 | 219.750→231.542 | 4217.917→4124.208 | 124897.709→98873.792 | 950.904→836.004 |
| 1 | window | 64.875→62.958 | 222.875→223.666 | 805.792→729.458 | 125841.417→120257.667 | 1212.764→1241.862 |
| 1 | review | 44.875→43.333 | 131.333→129.625 | 275.375→271.875 | 160219.834→97525.000 | 943.658→583.056 |
| 2 | q7 | 37.791→35.875 | 58.375→56.042 | 454.834→268.666 | 67814.750→89202.125 | 614.631→636.680 |
| 2 | window | 64.667→62.584 | 128.083→129.750 | 453.250→382.917 | 136826.208→108540.750 | 1007.441→958.256 |
| 2 | review | 43.875→42.166 | 80.667→76.583 | 214.667→202.584 | 122937.208→98344.833 | 837.956→620.552 |

The following 384 pairs include the server lookup. All times are in ms.

| Round | Input | p50 | p95 | p99 | Maximum | Total |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | q7 | 4.488→4.518 | 35.248→12.848 | 75.770→58.761 | 158.998→75.145 | 3119.100→2512.424 |
| 1 | window | 13.223→12.632 | 60.700→66.988 | 94.477→137.965 | 179.890→285.409 | 7793.765→8532.052 |
| 1 | review | 5.349→5.217 | 12.148→15.768 | 39.430→75.809 | 60.333→132.261 | 2643.259→2938.666 |
| 2 | q7 | 4.269→3.974 | 26.451→13.732 | 67.652→62.186 | 286.885→92.265 | 3423.849→2461.327 |
| 2 | window | 11.204→10.921 | 50.760→58.600 | 93.731→94.032 | 111.489→129.358 | 6427.330→6898.245 |
| 2 | review | 4.768→4.890 | 13.905→15.071 | 60.691→66.225 | 79.065→100.221 | 2672.608→2777.880 |

Validation p50 and p99 fell in all cases. Round-trip p99 fell on `q7` and rose on `window` and `review` in both rounds. Validation alone cannot explain the round-trip differences. We did not compare Rust timings or external service latency.

## Previous journal entries during reauthorization

The [two-market review](market_review.md) initially failed with Rust returning `invalid_response` after restart and reauthorization. The earlier reconciliation had left order `O8` from row 2 and one reserved lot. A new instruction at `committed` must preserve them. After separating prior reconciliation from the new instruction in [Python](https://github.com/hyophyop/qmtl/blob/next/python/qmtl/rechecked_commands.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/src/session/run_progress/rechecked.rs), restart of either DAG or world recovered the original three recorded commands and one simulated fill over ten inputs. New recording remained disabled until reconciliation of the new instruction.

Each of four installed paths read the [recheck cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/rechecked_commands.json) in 28 lookups. Four retained earlier commands and 20 contradictions failed. A further invalid reopen and wait both failed before another successful read of the original run. Including health, request and response bodies were 1,583B and 370,568B per path. `rechecked.jsonl` includes these checks, two-market recovery and a repeat of the 82 lookups above. This time the latter responses totaled 217,190B. Runtime timestamps can affect lengths.

The reader checks numeric types in the row and journal while parsing the command once. `retained.jsonl` compares the four admissible inputs in two rounds of 4,096 pairs each. On decoded inputs of 822–1,066B, timing includes validation, logging and flush with zero additional HTTP. The p50 range fell from 7.750–11.959µs to 7.042–10.083µs. All eight p99 comparisons fell. Totals fell in five and rose in three. These checks neither determine service authority nor estimate external latency.

## A journal request with a zero summary count

The journal still contained `O8` for one lot on row two after reapproval. When both `orders` and the summary count were cleared, both SDKs skipped the journal check. Against the [zero-count cases](https://github.com/hyophyop/qmtl/commit/18f84442), the old Python reader failed ten of 110 checks and the Rust reader failed the empty-list test. When a review response includes a journal, the readers now check its requests against their rows and the command list first. A journal with only price marks can report zero commands. Rows in the simulated path alone do not count as recorded requests.

In `journal-installed.jsonl`, each of four newly installed paths made 85 progress reads and 32 recheck reads. Including health, request and response bodies were 4,775B and 226,394B for progress, and 1,807B and 423,587B for rechecks. Each path accepted six recheck cases, rejected 22 contradictions and read the original run again after a refused reopen and wait. No mutation was requested. The two-market review reproduced ten inputs, three recorded commands and one simulated fill after each DAG and world restart.

`journal-empty.jsonl` compares the first fix with separate handling for empty journals. `journal-fields.jsonl` compares that first fix with the final Python reader, which compares posting fields without creating temporary lists. The one-minute load averages on the arm64 Mac with Python 3.11.18 were 14.59 and 16.60 respectively. We warmed up with 16 pairs and used two rounds of 4,096 alternating pairs for each of six inputs (771–1,066B). The times include logging and flushing the result, with no additional HTTP. In the final comparison all twelve p50 values, seven p99 values and ten totals fell. Empty-journal p50 fell from 4.208 to 4.042µs and from 4.292 to 4.125µs. The second round had higher totals for empty and mark-only journals. The comparison did not measure Rust journal validation or live account effects.

## Recording failure after reconciliation

We added [recording hold cases](https://github.com/hyophyop/qmtl/commit/a59c5127). After approval and reconciliation in a local world, changing only the inventory of the last replay produced `different_result` with recovery guidance. The first SDK revision rejected it because the active decision and permission for the attempt differed. If the operator committed a stop at the same point, the server obscured that decision with `version_conflict`. Five Python checks and one Rust check failed before the fix.

After a recording failure, completion, changed authority and stops in the refreshed decision take priority. When authority remains active, the attempt is held and the reader compares the recovery guidance with the summary. Neither test recorded a command at failure. Resuming the original run produced one command after correcting replay and zero after a stop. Another resume left both journals unchanged. All 133 related Python checks and 36 Rust library tests passed.

In `recording-holds.jsonl` each of four installed paths distinguished 24 valid observations from 41 stage or permission contradictions and 19 evidence errors. With reopen, wait and recovery controls, each path made 100 progress reads (5,615B requested and 272,107B returned including health) and 32 reauthorization reads. The test peer received no mutation request.

`hold-checks.jsonl` compares the first fix with reading authority once and checking recovery guidance only on a recording hold. With Python 3.11.18 on macOS arm64, we used decoded inputs for a candidate, a permitted recording, two holds and a stop. After 16 warmup pairs, we alternated order over two rounds of 4,096 pairs per input, including result logging and flush. Of ten comparisons p50 fell in six, stayed equal in two and rose in two. Both p99 and total time fell in eight and rose in two. Additional HTTP was 0B. The comparison covers local Python processing only.

## Reproduction

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/AGENTS.md). The initial round-trip measurements shared an M33 server. Prepare the source revision for each check separately.

```sh
stages=bacc7e079347d71fea9524f406539aed8c594ad8
drivers=3317d6c99130bb9764b87b0a878dd9fc744a30d8
counts=fc4137ac3d30216bb626a627332b2a7c3a0be71d
paired=00f3ad14a036dd4c6d2cc21acf3976c369a7eadc
git diff "$drivers" "$counts" -- python/qmtl/run_progress.py
tmp=$(mktemp -d)
git worktree add --detach "$tmp/checked" "$paired"
git archive "$stages^" python | tar -x -C "$tmp"
cd "$tmp/checked"
bash scripts/check_install.sh
uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels"
uv venv --python 3.11 "$tmp/runtime"
uv pip install --no-index --python "$tmp/runtime/bin/python" "$tmp"/wheels/*.whl
export PYTHONPATH="$PWD/python"
for order in '' '--reverse'
do
  uv run --locked python -m scripts.run_progress_probe --tools "$tmp/runtime/bin" \
      --before "$tmp/python/qmtl" --groups 384 --replays 4096 $order
done
```

In a separate shell, check the reauthorization change.

```sh
first_check=215c2072ad8b316716e4bedeec87acf2bed2c300
typed_check=4000b20535cfcb8da86e9c6614734dddfc5b3cbe
tmp=$(mktemp -d)
git worktree add --detach "$tmp/typed" "$typed_check"
git show "${first_check}:python/qmtl/rechecked_commands.py" > "$tmp/prior.py"
cd "$tmp/typed"
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.rechecked_command_probe --prior "$tmp/prior.py"
bash scripts/check_install.sh
```

In a fresh shell compare both journal changes with the first correction and run the installed checks.

```sh
first=dd57bfcc8a5481b31e2398c5eb1783b887267341
empty=93d8fd2405ba4ab4ca7f0b3ca17531429d9422f7
fields=490403ef2e7469e5757241672ac2f5728cd6954e
tmp=$(mktemp -d)
git show "${first}:python/qmtl/rechecked_commands.py" > "$tmp/prior.py"
for revision in "$empty" "$fields"
do
  git worktree add --detach "$tmp/$revision" "$revision"
  (
    cd "$tmp/$revision"
    PYTHONPATH="$PWD/python" uv run --locked python -m scripts.rechecked_command_probe --prior "$tmp/prior.py"
  )
done
cd "$tmp/$fields"
bash scripts/check_install.sh
```

In a fresh shell, check recording holds and the precedence of a stop.

```sh
first=d1db23c14faee46adef998c77e12b1bb9021c112
checked=33e29488701b03453488fd3179297900f078bd7d
tmp=$(mktemp -d)
git show "${first}:python/qmtl/run_progress.py" > "$tmp/prior.py"
git worktree add --detach "$tmp/checked" "$checked"
cd "$tmp/checked"
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.rechecked_command_probe --reviews --prior "$tmp/prior.py"
uv run --locked python -m pytest -q -W error tests/runtime/test_run_progress.py \
    tests/runtime/test_rechecked_commands.py tests/test_run_progress_contract.py \
    tests/runtime/test_campaign.py::test_failed_recording_observes_the_latest_decision
cargo test --locked --manifest-path rust/qmtl-sdk/Cargo.toml --lib
bash scripts/check_install.sh
```
