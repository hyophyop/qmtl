# Training, decisions and grading at their own observation times

Concept ID: `CONTRACT-FORECAST-REPLAY`

This `research` exercise links [immutable artifacts and delayed values](../architecture/semantic_types.md) to [decision rules](../architecture/decision_algebra.md). Authors supply frozen quotes. There is no order submission, approval, fill or change to balances. This exercise cannot verify actual feed arrival times or whether a model earns money.

## Three independent submissions

In the [sample and expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/forecast.json), merge the common `series` fields with the fields of each stage. Add `model` to the second request and `prediction` to the third. Both are `{run, digest}` references returned by the previous stage. Use distinct request IDs. Under the [SDK wire rules](../architecture/sdk.md), reject unknown fields, operators, versions and floating-point input.

| Request | Readable input | Result |
| --- | --- | --- |
| `fit` | Training history, feature, label rule, completion time | Delayed labels by origin, rises and sample count per feature, model fingerprint |
| `forecast` | One permitted model, quote and account at the decision, policy | Feature and score, direction, target, intent, proposal after outstanding quantity or a reason |
| `grade` | One frozen forecast, subsequent quote at the target | Forecast origin, target time, availability time, label and squared error |

Pin project and reader, market, series and version, run and original build, input and parent fingerprints. Lookups and restarts preserve completed results. The same request ID with different inputs conflicts. Never overwrite an observed sequence within a revision. Train a correction under a new revision and reference the new run and fingerprint. Exclude results of another reader, stage, build or revision and damaged data from new computations. Check current read access for the original subject on every lookup.

### Acceptance and completion

- Use a session supporting `forecast@1`. Market and series names have 1–80 ASCII letters, digits, underscores or hyphens, beginning with a letter or digit. Numeric inputs are integers from 0 to 2⁶³−1 inclusive. Origin time plus horizon must also fit.
- Reject invalid fields, expressions, times, prices and policies detectable within one request before acceptance. If checking against a predecessor or a source in the same revision fails after acceptance, `progress.complete` is false. Return the error code, stage and next action in `state`, `stage` and `next`. Use a new request ID for a corrected input.
- On completion return the computation in `progress.result` and run ID and digest in `progress.reference`. Use `trace` to inspect the original input. Digests use SHA-256 over compact JSON with sorted keys. They bind identifiers, inputs and results for comparison. The service checks permissions separately. Validate predecessors when reading or reusing a result.
- `fit`, `forecast` and `grade` freeze each quote by sequence within the same source market, series, version and reader. A decision can skip positions if event time advances by exactly 50ms per sequence. Receipt and application times cannot precede those of the prior step.

### History submitted in separate windows

Within one project, reader, market, series and revision, the same time rules hold when reading all committed and proposed quotes in sequence order. Submission order is irrelevant. For each new sequence, compare with the nearest committed quotes on either side when present. Event time advances by 50ms per sequence. Receipt and application times are each nondecreasing, allowing ties. Do not fill gaps or use missing observations as labels.

Even if quotes 11 and 12 are internally consistent, they cannot be at 650 and 700ms after quote 10 at 550ms. A mismatch at either boundary returns `source_conflict` at stage `research_time` after acceptance. Commit no new sequence, even from a valid portion. Check original times and submit correct data with a new request. Conflicting content on a known sequence has stage `research_rows`.

If a missing original or check prevents comparison at a boundary, hold that insertion with `recovery_required`. Results using only healthy existing quotes remain readable. If verified observations already conflict in time within one revision from an older installation, hold reads and computations in that scope. Submission order cannot select a winner. Compare originals with a backup and restore a consistent revision or submit a new revision. Other series, readers and revisions remain independent.

### Damaged source evidence

Return `source_conflict` if the original can be verified and the proposed content differs. If either the committed quote or its per-sequence check is lost, or the two disagree, select neither. Hold the affected sequence and dependent decisions with `recovery_required` even on a fresh ID, an identical retry or a submission including other valid inputs. Damage takes priority over an ordinary conflict.

Preserve the receipt and commit no result, reference or new source. Unaffected sequences, revisions and readers can continue. Once an operator restores the original evidence, look up the original run and resume a held request with its own ID. Use a new revision for corrections. This check covers damage where at least one independent record survives. Loss of both the original and its check requires a separate backup.

### Confirmation by owner

In the [partial write cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/confirmation_failures.json), a receipt can show completion only after the DAG manager commits the result with its source checks and the Gateway confirms the same submission and outcome. Missing or changed records require the affected owner to roll back and return `recovery_required` even when the write reported no error. Preserve a committed DAG result if only Gateway confirmation fails. Resume with the same receipt to confirm that result. Lookup and trace also verify both records and the sources of earlier stages.

[Appending a later result](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/study_append.json) grants no permission to change earlier evidence. When adding a forecast or grade, the DAG manager preserves earlier source checks and parent results. The Gateway preserves earlier confirmations. If an earlier record disappears or changes during the write, that owner rolls back the entire new write. Keep the acceptance receipt, withhold the result and reference and return `recovery_required` at `research_journal`. If only Gateway confirmation failed, retain the new result committed by the DAG manager. Resuming, repeating and looking up the same ID after repair must preserve the lineage and result, including after reopening.

### Referring to an earlier result

The [lineage recovery sample](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/study_lineage.json) follows the training behind a forecast and both the forecast and training behind a grade. When a principal uses a reference it received, each accepted definition and Gateway confirmation must agree with the DAG manager's result and source evidence. If either side is unverifiable, hold new calculations and lookups, resumes and traces of existing descendants with `recovery_required` at `research_journal`. Retain the receipt. Write no new result, source check, confirmation or permanent refusal.

Check agreement between owners before rejecting a submitted reference. Even an internally consistent result and local integrity check must wait for recovery if they disagree with another confirmation of the same run.

Restore the originals at the affected stage first. If only the Gateway confirmation is missing, use the original parent receipt to confirm that result again. Resume the held request with the same ID to commit it once on that lineage. Do not recompute intact results in the original revision. Unknown references, another principal's runs and stages or digests that disagree with intact evidence are refused with `model_not_allowed` or `prediction_not_allowed` as appropriate. Preserve previously committed refusals.

## Training and decision boundaries

The sample uses `ir` 1. Quote fields are sequence, event, receipt and application times in ms, bid and ask in integer ticks. Sequence and prices are positive and the ask exceeds the bid. Times are nondecreasing in that order. Training uses 2–256 contiguous quotes at 50ms event spacing. Receipt and application order cannot reverse. Market and series are named and the revision is a positive integer.

- `bidRise@1` is true if the bid is higher 50ms later. The final quote closes the preceding label. Apply each origin before its target. Its label is available only after applying the subsequent quote. Last training application ≤ model completion ≤ decision. These are historical times supplied in the replay.
- `spread@1` subtracts bid from ask. `ticks@1` is a nonnegative integer constant. `maximum@1` takes the greater of two values. `integer@1` and `stored@1` represent lineage through integer conversion and a storage round trip. Arrays start with the operation name followed by children or a constant. Maximum depth is eight. Any delayed `bidRise@1` within the expression gives `noncausal_input` at the feature port. Storage markers check dependencies and create no additional store.
- Forecast on the same 50ms grid after the training window. Decide after application of the current quote and account and before the target time. Divide the number of rises by the sample count at the matching feature. Report `no_estimate` when the bucket is empty. Return the score as a reduced fraction from 0 to 1 with positive denominator, target, horizon and unit. Callers cannot override scores or model coefficients.
- Grading requires the immediate successor sequence and exact target time. Read its label only after application. Square the difference between the score and 1 for a rise or 0 otherwise. Keep the label out of the original decision.

### Locating a delayed source

A delayed label in a well-formed feature of depth at most eight gives `noncausal_input` before receipt. In both SDKs, `context.source` is `bidRise@1` and `context.port` traces the path from `feature` to the input connected to that source. A unary operator adds `.input`. Maximum adds `.left` or `.right`. Return only the first location in left-to-right depth-first order. Do not echo requests or arbitrary strings. A corrected expression may use the same key. [Expressions and expected locations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/forecast_ports.json)

## From score to proposal

`threshold@1` uses three boundaries with `0 ≤ flatten_bps < decrease_bps < increase_bps ≤ 10000`. Multiply probability by 10,000 and compare without rounding. Flatten at or below the first threshold, decrease above it through the second, increase at or above the third, and hold otherwise.

This exercise uses nonnegative holdings and targets. Flatten targets zero. Hold makes no change. Increase and decrease without `size` give `missing_size`. Move only in the selected direction towards `up_to` or `down_to` respectively. An attained target needs no additional order. Intent includes all required lots before accounting for open orders, side, a positive limit price and expiry after the decision. Reject unsupported order types.

Different fill cursors for holdings and orders give `mixed_fill`. Deduct the outstanding quantity of a single live order with matching side, price and expiry. If it covers the full quantity, report `covered`. Opposite side, excessive quantity, uncertainty, unconfirmed expiry or conflicting terms require reconciliation. With three held and a target of eight, intent is to buy five. If one of the two outstanding lots fills, four held and one outstanding still leave a proposal for three.

If `size` is present, require `down_to ≤ up_to`. Keep current holdings when already beyond the target in the requested direction. Omit `standing` if there is no open order. Status is `live` or `unknown` and side is `buy` or `sell`. Quantity and price are positive.

`reason` explains an absent proposal. Check fill cursors first. A mismatch withholds target, intent and proposal. Hold, an attained target and missing sizing have no intent and give `hold`, `at_target` and `missing_size` respectively. Any standing quantity in these states takes precedence and gives `reconciliation_required`. Uncertain or incompatible standing terms with an intent also require reconciliation. The original intent remains visible for reconciliation and `covered`. A proposal has a `null` reason. All outcomes have `trading` false and empty `orders`.

## Independent check

Ten quotes yield nine labels. Two of three one-tick spreads precede a rise. Final application is at 575ms, completion at 600ms, decision at 610ms, target at 650ms and label availability at 655ms. Squared error for the observed rise is 1/9. Correcting the second quote in another version yields probability 1/3, a decrease and error 4/9. The original prediction and error stay fixed. This single observation checks timing and calculation. Model selection and predictive comparisons need separate validation.
