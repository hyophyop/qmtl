# From strategy submission to world performance

Concept ID: `CONTRACT-CORE-LOOP-GOLDEN-PATH`

An author defines a strategy once using the [Python or Rust SDK](../architecture/sdk.md) and submits it to a world. In world W, A and B can use the same feature while retaining independent evaluation and approval. C replays a different cutoff and receives only observations available at that point.

[Strategy authoring and run lookup](strategy_authoring.md) describes the proposed interface to this flow in both SDKs. A single run reference connects acceptance, results and outstanding obligations.

The result contains a request ID, DAG or strategy version, world, acceptance status and a read-only progress reference. **Submission alone grants no live authority.**

Scope the request ID to the authenticated principal and project. The same canonical request, including world, action and target version, returns the original receipt and the same run reference across reconnects. Reject changed content under that ID. Neither session nor calling convention enters the key. Check current read permission on lookup. Distinguish the original receipt from current progress and revocation status. If the outcome of the original effect is uncertain, hold reissue until the owner's records reconcile.

The Gateway commits the request key and run, canonical plan and executable definition, accepting build and time, and any required custody generation together. If the first write omits or changes any of these, roll back the entire acceptance as in the [receipt cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/receipt_confirmation.json). Do not acknowledge the receipt or request DAG execution before commit. Record the time observable only after commit separately and leave it unmeasured if lost.

On a read or retry of a committed receipt, check the original evidence. Missing or inconsistent parts block progress with `recovery_required` at `receipt`. Reconcile the originals before reusing the request. A lost reply preserves the confirmed run. A retry can reorder the same set of tags. A request with swapped bid and ask ports cannot reuse the key. If the original custody generation can no longer be confirmed after acceptance, retain the read and reduction scope in the handoff rules below.

Submit the [first data-only DAGs](first_run.md) through the same interface. Each DAG uses its own request ID. Retries must not add a duplicate publisher or subscriber. The world permits only approved data actions. Progress distinguishes service readiness, acceptance, read and publication grants, history readiness and the first valid result, with reasons and next steps for waits and rejections. Strategy promotion and order stages below apply only to trading requests.

### Project read access

The world owns the [read decision and revision](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/read_permission.json) per subject in a project. This research environment starts at allowed revision 1. Repeating a setting preserves the revision. Each change increments it once and commits the current setting and the decision together. Preserve valid settings and revisions on the first opening of an older journal. Reconcile its retained evidence before migration.

If either the setting or latest decision is missing or inconsistent, withhold reads, changes, submissions and resumes for that subject with `recovery_required` at `policy`. Roll back an incomplete change. Restore the original records and look up the same ID. Losing all evidence together may be indistinguishable from initial use and requires a separate backup.

Deny access with `read_revoked` while revoked. Even if read access has returned by response time, return `permission_changed` at `policy` when the revisions observed during the request differ. Preserve confirmed receipts and obligations. A new revision allows reading results again. An approval from an earlier revision cannot authorize new recording commands.

## Evidence at each stage

Concept ID: `CONTRACT-WORLD-LIFECYCLE`

| Stage | System decision | What authors and operators see |
| --- | --- | --- |
| Definition check | Validate the graph, input and time rules, required operations and feasible execution paths. | Authors see unsupported operations, rejection locations and available alternatives. |
| Data preparation | Discover inputs, backfill missing history and warm up before assessing readiness. | Authors see covered intervals and outstanding inputs. |
| Replay and evaluation | Pin strategy and data versions and evaluate performance, risk and behavior. | Authors see outcomes and failure evidence. Operators see reproduction conditions. |
| Promotion candidacy and simulation | World policy records evaluation success and candidate selection separately. Simulation checks orders and state transitions. | Operators see selection reasons, the [execution plan](../architecture/placement.md) and qualified loads. |
| Approval and activation | Issue live authority only within the explicitly approved scope and track its application. | Operators see approver, targets, expiry and reasons for pending application. |
| Execution and reevaluation | With valid inputs and authority, the [executor](../architecture/execution.md) makes a final check for each command. | Authors use rejections, fills and [world contribution](../architecture/portfolio.md) to plan their next experiment. |

Compare input selection, decisions and rejection reasons in replay and simulated real time given identical initial state, receipt and application history, dataset cutoff, graph, build and policy versions. Observe external fills or provide them as test inputs. Bind these conditions and the result ID to each evaluation.

### Follow the evidence for one run

The [independent recording cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/world_lifecycle.json) compare `progress.lifecycle` for one receipt across lookup, resume and restart. A bare receipt or unverifiable evidence cannot establish a stage. This read-only summary cannot grant authority.

- `result` is `binding.assessment`. Follow the same `proof` through `binding`, `history`, `support`, `execution` and `trace.timing` for the definition, input versions and cut, backfill, policy, plan and load envelope. `data` is `ready` for prepared history, `missing` for an identified gap or `unconfirmed` without confirmation.
- `evaluation` is `passed` after matching replay and meeting the evaluation criteria, `failed` for a confirmed evaluation failure or divergence and `unconfirmed` without a verdict. The existing `progress.evaluation` preserves the evaluator's raw code. `nomination.selected` and `reason` give the pinned policy's selection and grounds. Replay only, an old build or an unsupported load can exclude a passing result. The reason for selection is `eligible`. `simulation` counts simulated commands and assumed fills, or is `null` without simulation. See `orders`, `posted` and `account` for actual postings.
- `approval` points to the revision resulting from the last explicit approval. `application` links the current `goal` to the revisions after commitment, acknowledgement of application and reconciliation in `committed`, `applied` and `reconciled`. Subtract one from each revision to find the preceding `revision` in `trace.events`. Inspect that event for principal, time, expiry and decision evidence. Absent evidence is `null`. See `state`, `decision` and `allowed` for current holds and recording eligibility independently of historical approval.
- Check earlier deliveries in order as well. Activating a recording requires explicit approval for that account. The approver activates and rechecks it. Only a committed recording can be rechecked. A renewed approval needs a new activation. After a stop, only application and reconciliation of that stop can follow. A commitment can be applied once and then reconciled once. The latest approver, limit, expiry and stop scope must match the decision. Both SDKs reject inconsistent order or scope with `invalid_response` even if the events and summary were changed together.
- The returned `review_scope` includes every coordinate in the same `binding`, the designated approver, and the limit and expiry in the decision. Renewal preserves the limit. Check that the recorded time of each approval, activation, recheck, application and reconciliation of a recording precedes the expiry of the corresponding approval. The time of lookup and the commitment, application and reconciliation of a stop have no such deadline. A later expiry still allows inspection of past delivery and withdrawal.
- `obligations` is `null` before allocation. Afterwards it describes this run's charge, holdings, outstanding orders and pending cancellations. Obligations can outlast reconciliation of a stop. Late notices update the same ledger as the withdrawal evidence below. Across both modes and SDKs, a lost acceptance reply, concurrent reads, restart and changes in read access cannot automatically resubmit the request or reinstate old authority.

When `lifecycle` is present, both SDKs check it against the result ID, history preparation, evaluation, simulation, original candidate hold `decision.candidate_hold`, approval and delivery events and the slot ledger. No original hold means nomination succeeded. Later holds remain in `decision.reason`. A trail attached to a bare receipt or inconsistent with evidence in the reply yields `invalid_response`. Earlier replies without a trail remain readable under their original checks without filling gaps.

## Reevaluation and suspension

Concept ID: `CTRL-CAMPAIGN-TICK`

When inputs become ready, evaluation ends or policy changes, the world uses the prior stage and new evidence to advance, hold or suspend. Record the previous state revision, triggering event and rationale. Repeated delivery of one event cannot advance the lifecycle twice. World policy specifies which transitions are automatic and which require human approval.

- **Failed evaluation** holds promotion and identifies failed conditions and what to reevaluate.
- **Data gap, expired or revoked authority, or lost execution qualification** blocks new exposure while outstanding orders remain under observation. Track a stop request separately from resolution of remaining obligations.
- **Resumption** requires fresh checks of input continuity, policy and authority, ledger reconciliation and execution plan eligibility. Restart does not extend authority. A changed version or placement outside the approved scope requires review.

## Approval and execution readiness

Concept ID: `CTRL-LIVE-PROMOTION-GOVERNANCE`

Report progress of an activation request using the following evidence.

| Status | Required evidence |
| --- | --- |
| `accepted` | A request ID was issued and the request accepted. |
| `committed` | The world finalized and recorded the decision and authorization revision. |
| `propagated` | Required executors confirmed application of that revision. |
| `reconciled` | Inputs, ledger and executor state have been reconciled with the decision. |

Revocation can also reach reconciliation. Report current permission, input readiness and support for requested latency independently. Confirm transmission from send records and fills from separate notices.

## Recording-only submissions and withdrawal

[Recording requests](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_service.json) use the same submission API with a separate `paper` world. `evaluate` calculates hypothetical commands from observed history. `simulate` records the commands from those decisions once in a recording adapter. Neither action grants external dispatch. `withdraw` is a new request for a simulation run ID owned by the same subject. It preserves recorded commands and outstanding obligations. The `research` data grant cannot activate a strategy.

- Use the retry key above. Freeze `kind`, the [canonical strategy](../architecture/sdk.md) `strategy`, the ordered `recording`, `placement`, `latency` and `artifact`. Bind the service build selected by `current` at first acceptance. Earlier results remain readable after a build change. An incomplete run cannot issue commands under a different build. A change of history or placement requires a new request.
- `recording` with `schema=1` contains initial settings, history and ordered events. Relative milliseconds `at` give occurrence, receipt and application in that order. Exclude bars applied after the initial cut from warm-up. `capacity` is additional unit risk available to this run. `inventory` is the opening position. The simulated venue immediately confirms new orders and price amendments. Cancellation waits for separate confirmation against cumulative fills. Timer withdrawal and authority expiry are independent.
- `local` executes the batch on the prepared core. `worker` transfers the same inputs to an isolated process. Both preserve order and command ownership. Only `exploratory` batches can run here. Hold `required` latency requests as `unqualified` when evidence for the selected path is absent.
- After Gateway acceptance, WorldService commits a per-target activation or withdrawal revision. The executor applies it, then reconciles input positions, the account ledger and recorded commands. Recovery verifies the stored prefix against the same inputs and applies only its suffix. An activation older than a withdrawal cannot restore permission. Lookup and trace do not advance stages. Show simulation permission, reconciliation and live authority separately.

## Controls for organizations running multiple strategies

**[D4 · Live approval](../design/README.md)** — The world automates evaluation, simulation and nomination. Initial live use and any expansion beyond an existing approval require explicit operator approval. Research data submissions require no trading approval.

By default, institutions separate author and approver and reject self-approval. Bind actor, role, data, model, graph, build, placement, policy, account and load scope to the approval. Reassess evidence on change or expiry. Rollback cannot automatically restore prior dispatch authority.

Use the same strategy after successful evaluation and simulation. Missing approval blocks new live exposure. A restart within scope requires rechecking current authority and readiness before resumption. Adding an account outside scope blocks new exposure on that account until new approval. Existing approval cannot expand automatically.

Distinguish a strategy or world stop from an account-wide stop. Show enforcement times per target, unresponsive executors, outstanding orders, cancellations, remaining obligations, assigned operators and evidence for resumption. Acceptance of a stop request does not establish resolution. Operations requiring [parent limits and external reconciliation](../architecture/portfolio.md) need an environment with corresponding evidence.

In the [recording handoff example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_service.json) simulation belongs to the owner generation at acceptance and world commitment. The same owner can resume after restart only with matching records and current permission. Restoring a backup to a new owner retains receipts, commands and pending reservations for inspection. Incomplete simulations of the old owner are held with `authority_changed`. Preserve completed records and clear current permission. Withdrawal and reconciliation remain available. A new simulation requires a new request and checks of current authority. No stage grants live trading rights.

## Read-only result examples

These examples are hypothetical. Suppose B1 requires low latency and receives quotes every 50ms. The 50ms describes arrival spacing. Specify a deadline and acceptable miss rate separately.

| Stage and outcome | Evidence visible to the author | Operator's next action |
| --- | --- | --- |
| Simulation possible, live held | A plan tested for 1 market was requested for 2 markets, yielding `unqualified`. | Test the requested load or consider another plan within the approved scope. |
| Latency requirement unmet | Event preservation and capacity passed but deadline miss rate exceeded budget. | Resolve the bottleneck and retest the same strategy and load. Never silently select a slower path. |
| Socket deadline met, host loss untested | A request for host-loss coverage on a plan tested only for process restart yields `unqualified`. | Retest including recording and restoration costs for the requested failure scope. |
| Ready after retest and approval | Evidence for the requested load, activation revision and reconciliation record. The first decision produced no order. | Observe execution and confirm the next evaluation time. |
| Recovery after a data gap | Last applied position, restored interval and evidence for each resumption condition. | Verify valid authority and reconciliation before resuming under policy. |

For the same strategy version record when authoring starts, submission, data readiness, executability, first valid decision and elapsed times between stages. Report cold preparation separately from reuse of a warm executor. Link steady-state per-quote latency to [replay verification](../verification/replay.md), including load range, equivalence, capacity, latency verdicts and raw records. Mark unmeasured conditions explicitly.

Show authors the triggers, private-state recovery and reasons for unsupported cases per SDK and build. Scope each result by feed and markets, account limit sharing, venue rule version, load and failure coverage. Report [action budgets](../verification/replay.md), latency distributions, required sends, unissued and unfinished commands and justified blocks. Distinguish evidence for recorder acceptance, recovery guarantees, socket writes and external effect. Recheck affected evidence when conditions change.

## Recording an approval rehearsal through reconciliation

The [independent case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/campaign.json) uses `campaign` in `paper` for a bounded approval and halt rehearsal. It provides no venue connection, live credentials or live execution. Use separate author and operator credentials. A machine administrator or local project owner cannot establish that two independent people took part.

1. Submit the same strategy, history and input as evaluation and simulation, plus a supplement, account and slot. Pin the initial submission and supplement separately. Where 60 closed bars are required, use only supplements observable by the cut. Never infer missing or conflicting evidence or versions. Exclude replay-only slots with earlier cuts from the world roll-up.
2. `institutional@1` rehearses at most 64 events. Require the necessary history and at least two valid quote judgments with no gap, unavailable input or reservation failure to select a candidate. Execute full and incremental computation on the same history and report the first difference. Distinguish simulated orders, fills, risk and outstanding obligations. The policy evaluates behavior and reproducibility. Profitability review remains separate.
3. The operator checks the evidence digest bound to the original inputs and results, account, limit and expiry before explicitly approving. Activation is a separate request. Prior approval cannot cover changes to author, policy, observations, computation, model, build, placement, load, account or execution conditions. Only permit the designated recording adapter after application and reconciliation. Insufficient mandatory latency evidence yields `unqualified`. Approval never grants live authority.
4. Match operator event ID with target, expected version and contents. The same event returns its original decision. A delayed older version cannot modify current state. Stops cover one run, an account or the world. Each stop includes previously stopped runs. Keep this membership history separate from the original blocking version and application time for each run. Later stops never redeliver that version, restore approval or reverse the allocation release. A receipt preserves its own targets and outstanding acknowledgements at commitment. Run lookup shows each target once across all stops that included that run, the corresponding request IDs and current application status. A later narrower stop never hides earlier outstanding acknowledgements. An account stop validates only its own runs. Damage in another account requires recovery there and cannot prevent this stop. Block new recording at commitment and track application per executor, outstanding reservations and settlement. Late notices remain bound to recorded orders. Do not inherit grants across custody or build changes. After restart recheck scope, validity, continuity, ledger, placement and current permission and record the results.
5. Read-only results link receipt, discovery and backfill, assessment and candidacy, simulation, approval and delivery, application, reconciliation and [world book](../architecture/portfolio.md) by run ID. Two independent slots use identical B1 quotes and their own assumed fills. Order and fill identifiers are scoped per run. Separate starting inventory and new fills. This exercise alone uses 100 cents per tick, 10 cents per filled lot and the last bid for valuation.

### Reevaluation events and approval scope

In the [reevaluation cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/campaign_governance.json) the operator submits `action="tick"` to World `review`. Along with the usual ID, run, expected revision and proof, send a positive increasing `cut`, the complete observed `scope` and four booleans, `continuous`, `qualified`, `ledger` and `authority`. These are external evidence of input continuity, path qualification, book reconciliation and current authority. A positive report cannot override World checks on ownership, build, read permission, review support or expiry. Redelivery returns the original receipt. A changed body on the same ID gives `request_conflict`. A new ID at or below the last cut gives `stale_evidence`. Keep the prior revision, cause, time, scope digest, changed coordinates and four signals in the transition.

- Lookup returns `review_scope` with the immutable `binding`, model, author and approval roles, designated approver, custody generation and approved amount and expiry. This recorded strategy embeds its model and operations in the canonical declaration and runtime build. No other model is implicitly authorized. Any differing coordinate gives `scope_changed`. Submit new evidence to review additional accounts, higher allocations or changes in build, policy or placement. An assigned run retains its original account and allocation.
- Negative evidence blocks new exposure. After a gap, unqualified path or ledger discrepancy, a fresh healthy tick still requires replay of the original input, a ledger check and operator `recheck` before application resumes. After an observed scope change, revocation or expiry, restoring the old scope leaves `reapproval_required`. A fresh healthy observation matching the original scope, explicit approval, verification, activation, application and reconciliation are required. Restart cannot extend expiry. This path cannot undo a stop.
- At 1,024 ordinary review events, hold new exposure and reject further ordinary events. Reserve three additional entries exclusively for a stop decision, acknowledgement of its application and reconciliation. Neither expiry nor a full history releases existing reservations.
- Remaining [risk limits by action](../architecture/execution.md) belong to a slot. Each stop shows the executor generation, handoff owner, pending application, pending reconciliation or acknowledgement and the remaining orders, cancellations and quantities. One acknowledgement cannot clear another executor. Reservations survive acknowledgement until independent fill or cancellation evidence arrives.

### Prices and operator evidence in the recording exercise

In the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/campaign_consistency.json), `support.scope.observed.positions` gives the sequence numbers of the first and last arriving quotes. `applied_positions` gives the market positions after the last strategy transition. A sharing candidate reads its position there. Duplicate and outdated quotes count toward arrival load without moving application backward. Sharing still requires the [other checks](../architecture/placement.md) on inputs, access and order.

The world selects the greatest source sequence among quotes actually posted to the account within the same feed, market and session. Only before any quote has been posted may the world value the account using the assigned slots’ opening quotes. Each slot retains its opening cost. Exclude future simulation prices and replay-only slots. Read the opening or recorded origin, feed, market, session, sequence and source time in `account.valuation_source`. Hold valuation for different sources or if quotes at one sequence disagree on source time, bid or ask. Report the reason and leave net profit and net assets in the summary `null`. Reconciliation of obligations and validity of prices are independent. Preserve the posted order of commands, notices and settlement and keep stops and late fills available.

Success requires durable operator request, response, targets and required transitions together. Check stop targets against the original list for that request. Report `recovery_required` when the per-run view disagrees with a receipt or committed operator evidence is lost. Damaged evidence cannot release an ID for another request or restore approval and recording authority. Roll back the entire change on failure before commit and allow an identical retry. If only the response is lost after commit, return the original response.

### World capabilities and evidence by market

In the [first consumers and ledger expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_review.json), the operator sets the world's review capabilities. Authors cannot weaken requirements or add capabilities. `explain` checks the consumers used by a request in order, alignment at `inputs.alignment`, partial quotes at `output.partial`, attribution at `orders.owner`, shared limit at `account.limit` and policy at `review.policy`. Report the first missing capability and location with `unsupported_capability`. Supported replay and simulation remain available without world review. Losing a capability blocks further recording while preserving evidence lookup, stops and reconciliation of late notices.

In `ready()` in both SDKs, `campaign.market` identifies the primary market for recorded orders. The legacy `warmup` count applies to the template named in `warmup_for`. Read `history` in `explain` for each declaration. The `review_capabilities` list reports features observed at the world. An empty list means none are enabled. The value is `null` when unobserved. This read cannot authorize submission or activation.

- `institutional@1` reviews [quote decisions](../architecture/sdk.md). A target alone is ineligible. The declaration determines required closed bars. Two-market M needs none. While waiting for the first quote on either side, retain preparation row numbers and original unavailability reasons. Require at least two valid quote decisions starting at the first event with both positions. An already expired peer at that event or subsequent expiry, gaps or failed reservations preclude selection. Include preparation rows in the 64-event bound, input comparison, load and valuation quotes. Declarations requiring equal occurrence times keep that rule.
- The recording account owns only X bids for the author slot. Y also triggers judgments. Attribute X orders triggered on Y to X. Distinguish received first and last sequences and counts by market from applied positions. Value the account only on X quotes. An [opening Y order](../architecture/sdk.md) and its fills share the simulation limit and hold world recording with `replay_only`. Recording authority after approval still requires application and reconciliation.
- Recording `amend` applies to the remaining quantity of the same order on simulated confirmation. Keep the original slot, cumulative fills, size and fee rules. Excess incremental cash leaves the earlier reservation intact. Attribute subsequent fills at the amended price. Late notices after a stop must agree with recorded commands and their order. Never infer the price of a fill after an unrecorded amendment. Submission, simulated replies and fills, and recording book attribution do not establish live effects.

The summary identifies preparation rows and the market, sequence and row of the first valid judgment. Retain the initial reason in the trace and end the missing input advice once ready. Show the first failed alignment once both markets are present, even when a later judgment succeeds. Use the first preparation row as the hold location only if the other market never arrives. Distinguish simulated commands and fills, this run’s recorded commands, fills, cancel requests and confirmations, and outstanding reserved lots for the account. Leave unobserved venue responses and measured PnL unset. Show the slot’s recorded net result as confirmed attribution only once this run has joined the account, completed recording and reconciled the ledger. Retain current valuation while an outstanding order keeps attribution provisional. [Exclusion estimates](../architecture/portfolio.md) require separate comparison inputs.

The [multi-market load case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_review.json) follows the periods, queue and deadlines of the [synthetic load criteria](../verification/replay.md). Alternate X and Y and alternate the X bid between 4 and 5. The peer always expires in the one-second control. The delayed control adds an 80 ms wait to the first simultaneous input only. For each condition and each recording file or local socket, run both SDKs in forward and reverse order. Use a fresh process without warmup and observe through the final input, log and send. This tests the strategy path and leaves the 64-event review bound and deployment qualification unchanged.
