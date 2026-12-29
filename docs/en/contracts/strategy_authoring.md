# Write a strategy once and submit it to a world

Concept ID: `SDK-AUTHORING`

After the [first run](first_run.md), start with the example below. The author chooses the rules, input and world. The SDK translates the declaration into the [common strategy IR](../architecture/sdk.md). The world manages [evaluation through performance reporting](core_loop.md). See [SDK evidence](#sdk-evidence) for coverage and reproduction by task.

## First strategy and result

The example project has a pinned input called `day1` and a recording world called `paper`. These examples request evaluation only. The project resolves `day1`. In another project change the input binding and keep the strategy code.

Read the blocks of one language in order. See the [complete examples and run commands](../verification/authoring_guide.md). The command-line examples take one fresh directory path and decline an existing directory. Ignore field order and whitespace when comparing summaries. The first creates a local project under a fresh output directory `folder`. Use a `pathlib.Path` for `folder` in Python. In Rust prepare a `PathBuf`, import `use qmtl::Strategy;` and run inside a function that can propagate errors with `?`. The [expected first evaluation and exports](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/authoring_guide.json) apply to both languages.

```python
from qmtl import Quotes, Session

project = folder / "paper"
maker = Quotes("X", minimum=5, maximum=12, ceiling=2, lots=1)
with Session.local(project) as session:
    world = session.world("paper")
    run = world.submit(maker, data="day1")
    result = run.wait().summary()
```

```rust
use qmtl::{Feed, Session};

let project = folder.join("paper");
let maker = Strategy::quotes("X", 5, 12, 2, 1, None)?;
let session = Session::local(project, Feed::Guided)?;
let world = session.world("paper")?;
let run = world.submit(&maker, "day1")?;
let completed = run.wait()?;
let result = completed.summary();
```

Inspect the result with `print(result)` in Python or `println!("{result}");` in Rust. The first decision is `empty` on quote 41 of X. Of six rows one is a duplicate, leaving five decisions and zero orders. Writing files is optional for a first evaluation.

The first result shows the request ID, run reference, evaluation interval and input coverage, first decision or blocker, kind of result and next action. For ambiguous names show only permitted candidates. For missing data identify what to prepare. Authors need no manual file parsing, wire objects, placement, backfill orchestration, timing or resume sequence. The same argument also accepts a prepared `Recording` or versioned input reference.

- **Default action** is evaluation in the chosen world. Omit `data` only if the world has a single configured default. Pin and expose the cutoff, input revision and default policies. Omitted placement means `auto`, choosing a plan that meets all requirements. Never infer the connection mode, receiver plan, account or approval scope. For remote use, change only session creation to `Session.connect` or `Session::connect`.
- **Additional actions** take the same strategy. Python's `world.submit(maker, data="day1", action=simulate, placement=worker)` and Rust's `world.request(&maker, "day1")?.simulate().placement(worker).submit()?` select a recording simulation. Choose `campaign(account, slot)` for world review. Each action has its own request and result. Internal stages driven by world policy stay linked to the original run. Evaluation implies no simulation, review or live approval.
- **Preview** with `explain()` on the same request. Show expanded rules, defaults and their sources, required history, triggers, permissions, builds, candidate plans and rejection reasons. Local declaration checks can run offline. Mark facts requiring a world query as unverified. Preview creates no subscriptions, orders, reservations or approvals. When submitting against a pinned preview, require reconfirmation if its premises changed.

Offer common submission alongside existing `Session.submit`, `run_strategy` and `submit_campaign` paths. Preserve the simulation default for Python `Trial` and the explicit choice in Rust `Trial`. When passing such an object to the new API, preserve its action and report conflicting actions or placements before sending. Both languages must expose detailed inputs, history supplements, recovery scope, deadlines and artifact selection.

Before connecting, inspect [features and first use](../architecture/sdk.md) with `explain(maker)["required_features"]` in Python or `maker.explain()["required_features"]` in Rust. For instance `/decision/updates/0/2/1` denotes the first argument of the first assignment expression. Recheck requirements after editing state. The world verifies builds, permissions and eligibility.

### Recording world inputs and request references

The [selection, recheck and lost reply examples](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/world_submission.json) cover `paper` with `authoring@1`. The only default in the example is `day1@7`. `gap@7` omits one closed bar from that recording. With no deadline requirement the example project's automatic placement chooses verified local computation. Explicit `worker` requires isolated computation. Unsupported deadlines cannot be relaxed.

1. Check the current subject's read permission first. Resolve names and `name@revision` only within the readable set. Omission requires exactly one readable default. Inaccessible and absent names both give `missing_data`. `ambiguous_data` lists only readable candidates.
2. `explain` fixes the input revision and content, placement request and choice, policy, read revision, build and custody. Changed premises at submission give `recheck_required`. Read revocation takes precedence. Planning grants no acceptance or execution rights. Compare an accepted key against its original interpretation. A retry cannot reinterpret a name at a different revision or create a different run.
3. Both SDKs must durably record a private reference per project, subject and world before a write. Use `world.requests()` to find local request IDs including uncertain ones and `lookup` with current authority. Keep the request and resolution evidence, excluding endpoints and credentials. If recording an automatic ID fails, return `request_id_required`. If an explicit ID cannot be recorded either, stop with `reference_unavailable`. Report a lost reply as `outcome_unknown` with the original ID. Duplicate submission does not automatically resume accepted work.
4. Waiting on a finite run performs reads only. Return at completion, a hold or the selected stage. If it is not reached by the deadline, report `timeout` with the request and run. An evaluation interval can finish with an unavailable decision. Distinguish the first hold and missing input, simulated commands and actual effects. Withdrawing a simulation is a separate request and conveys no cancellation confirmation.

### Recovering an uncertain request

Account for the [same request ID in two stores](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/request_recovery.json). The first device can stop before acceptance after saving `day1@7`. If the same subject submits `gap@7` under that ID on another device, `world.lookup` on the first device stops with `request_conflict`. It cannot return a handle to resume or withdraw the other run.

1. Synchronous and asynchronous `world.lookup` check current read authority and the server's acceptance result first. Keep the original refusal when reading has been revoked or a request was never accepted. A local file cannot grant permission or prove acceptance.
2. Each readable receipt has an opaque reference scope for the authenticated project, subject and world. Use `reference_scope` when included in the lookup response. With an earlier server that omits it, read the scope through `references` in the same session. A malformed scope gives `invalid_response`.
3. Inspect just the private reference for that scope and request ID. If absent, read the authorized receipt as on another device. If an existing file's format, ownership, permissions or integrity cannot be verified, stop with `recovery_required`. Damage to a different reference does not block this lookup.
4. Match a present reference by the resolved action, execution plan and input binding. A name and a pinned reference resolving to the same revision have the same meaning, as do an omitted default and its explicit value. Do not restore an old read grant. On a mismatch, return `request_conflict` and preserve both file and receipt. Use a fresh ID to submit a new plan.
5. Lookup does not write references or automatically submit, resume or withdraw. An existing handle reads against its original receipt. Resumption and withdrawal remain explicit actions after verification.

### Reading and resuming a receipted run

As in the [two-run example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/accepted_run.json), restoring a server can take its acceptance history back to an earlier point. A new run assigned to the same subject, request ID and plan has a distinct identity.

- `world.lookup(request_id)` finds the current acceptance. An existing handle's `status`, `result`, `trace`, `wait` and `resume` address only the **run ID in its receipt**. The server selects the target before acting. The client also checks the entire returned receipt against its original.
- Revoked read access gives `read_revoked` first. When the original run is gone, stop with `not_found`. No fallback to the request ID or automatic resume or submission is allowed. Reconcile any current acceptance for the same ID against the original receipt before use.
- A lost resume reply preserves `outcome_unknown` and the original request ID. Inspect status through the original handle or read the current receipt to check progress and run identity without retransmission. Withdrawal remains a separate request targeting the original simulation.
- This guarantee applies to an existing handle with a receipt. Private references for uncertain requests may lack a run ID. If all server acceptance and ledger records and the received receipt are lost, an ID and plan alone cannot identify a past run.

### Deadline for waiting on a run handle

Python `run.wait(timeout=seconds, stage=stage)` and Rust `run.wait_until(stage, duration)` follow the same [clock cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/wait_deadline.json) for synchronous and asynchronous clients. The default is ten seconds with an optional target stage. These rules apply to accepted recording runs.

- A positive interval starts on the monotonic clock when waiting begins and excludes its endpoint. Dispatch, transport, response checks and time between reads all count. Start no new read at or after the deadline. Discard results and errors that have yet to pass validation when the interval ends.
- Zero requests one fresh read with current authorization under the ordinary transport limit. Never retry or substitute a saved summary.
- Return an observation checked in time on completion, a hold or reaching or passing the requested stage. Preserve an earlier lookup error. On expiry or an unmet single sample, return `timeout` at stage `wait` with the original `request_id` and `run`.
- Expiry and cancellation of the wait leave the run and orders unchanged. Read again with the same handle. An in-flight read can finish later. Scheduling or an ongoing system call may delay return of control to the caller.

### Stages and completion of an accepted run

Both SDKs check progress in `paper` against the [stage, hold and completion cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_progress.json). A contradiction shared by progress and summary still yields `invalid_response`. This applies to the initial receipt and all later reads and resumes. Rejection cannot satisfy a wait, resubmit, resume automatically or place an order. The earlier handle can read the original run again.

- During evaluation, simulation or withdrawal, `state` and `stage` agree on `accepted`, `committed` or `propagated` while progressing. Completion requires all three of `state=complete`, `stage=reconciled` and `complete=true`. Before propagation `allowed` is false. Completion alone says nothing about current permissions or order cancellation.
- A hold carries a reason distinct from a progress state. It preserves the last observed stage with both completion and permission false. Without a review decision, only acceptance or a hold at acceptance is possible for a campaign. A failure site such as `dag` reported by the gateway with `phase=accepted` is diagnostic. It cannot imply a later execution or review stage. Research states `history_ready` and `following` cannot serve as hold reasons.
- With a review decision, `stage` matches its `phase`, except that `held` maps to `evaluation`. The state is the hold reason when present, otherwise the decision phase. Pending approval (`missing_approval`) appears as `candidate`. A held evaluation, candidate or approval has no execution goal. Commitment, propagation and reconciliation require a record or stop goal.
- The world permits a recording attempt (`active`) only for a reconciled record goal with no blocking reason. Progress `allowed` normally matches that value. A record goal can have work left after reconciliation. Past completion is independent of current authority. A stop goal always reports `withdrawn` and completes at reconciliation. Orders can remain outstanding.
- If replay verification or recording fails after reconciliation, check the latest world decision. Completion or changed authority takes precedence. Only an unfinished paper recording that remains active may report a hold with `active=true`, `allowed=false` and `complete=false`. Its `state` gives the recording failure and `stage` remains `reconciled`. Progress, pending approval, withdrawal, connection or access failures and unknown outcomes cannot serve as this reason. The summary repeats the nonblank recovery guidance (`next`) unchanged. Observing a hold never retries recording.
- Counts of rows, commands and hypothetical commands are integers matching the respective lists. Orders are required. Omitted rows or hypothetical commands mean empty lists. At acceptance, a diagnostic site, before propagation of an evaluation or simulation, and in a separate withdrawal, there is no history of this run's own. Hypothetical commands belong only to an evaluation. Recorded commands belong to a simulation or to a recording campaign after reconciliation. A campaign handling a stop can retain commands already recorded by that run.

When a recording is authorized again, earlier commands can remain while the current instruction is `committed` or `propagated`. As in the [recheck cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/rechecked_commands.json), accepting such commands requires an earlier reconciliation followed by `recheck` in a decision history for the same proof. Check application, reconciliation and any stop in order from initial approval and activation. Event revisions run consecutively from 1 through the revision preceding the current decision. The current target version is the revision immediately after the latest recheck. Propagation also requires the subsequent application.

Whenever a review response includes a `posted` journal, its new, amend and cancel requests must match the `command` at each one-based replay row and the recorded `orders` in order, including during reapproval, after reconciliation and during a stop. A command count of zero requires zero requests in the journal. Both an empty journal and a journal containing only price marks have no commands. Fills and cancellation confirmations do not count as requests. Command rows increase and command IDs are unique. Check the market omitted from the posting against the row. Preserve prior quantities and reservations. New recording permission and completion require reconciliation of the new instruction. Internal consistency of a response cannot independently authenticate a server journal.

<a id="observed-run-rows"></a>

### Check every row in a run result

In the [row cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_rows.json), evaluation and simulation check all observed rows. This includes partial and complete results, events after the first decision or hold, duplicates and rows without commands. Earlier `authoring@1` summaries without first-decision details follow the same rules. An empty prefix requires no rows.

- Evaluation and simulation check [named output](../architecture/sdk.md) declarations in the receipt even before the first judgment. Only `compose@1` in IR 3 can declare `decision.outputs`. Check the list size, the shape of each `[name, unit, expression]` array, names and units as in the [receipt cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/aligned_outputs.json). Reject invalid declarations or duplicate names with `invalid_response` before returning a run reference. Earlier receipts without output declarations remain readable.
- Each row uses the [recorded comparison](#recorded-comparison) fields and types for the original event, automatic flag, judgment flag and decision output. Event, receive and application times cannot go backwards within a row. Automatic events are timers. Keep a skipped decision and its reason separate from an actual output. A bid requires a positive quantity in lots. A quote on Y can trigger an order for X. Check commands separately as described below.
- For IR 3 start checking [private state](../architecture/sdk.md) at the accepted strategy’s initial values and version zero. Every row must preserve exactly the declared names and units. An unchanged version must preserve all values. With declared slots the version may advance one step, including writes of unchanged values. IR 3 with no slots keeps empty values and version zero. Earlier IR rows omit `private`.
- Reject the reply with `invalid_response` on any invalid row. Read again using the original receipt. Checks cover the observed prefix in a single reply. They do not recompute all decisions or confirm command fills.

### Check commands against recorded rows

Each observed row in an evaluation or simulation response includes `command`. A `null` value means no command. Reading non-null commands in row order must reproduce `hypothetical` for evaluation or `orders` for simulation. The opposite list stays empty. Apply this check to the observed prefix even before completion. Review and separate withdrawal follow the ownership rules for their stages above. An amendment or cancellation **request** does not establish venue approval or cancellation confirmation.

- A new order is `[command ID, "new", market, price, quantity]`, an amendment is `[command ID, "amend", target order ID, price]` and a cancellation is `[command ID, "cancel", target order ID]`. A command ID appears once per observed prefix. Multiple commands can reference the same target order ID.
- IDs and markets use the comparison name convention (1–80 ASCII letters, digits, underscores or hyphens). Prices use signed 64-bit integer ticks and quantities use positive unsigned 64-bit integer lots. Values and types must agree between rows and the list. A boolean cannot supply a quantity.
- In the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_commands.json), matching counts alone or the same malformed command on both sides cause `invalid_response`. Read again with the original receipt. This checks consistency within one response. The source journal is needed to detect valid values changed identically on both sides.

### Reopening the original run after closing a session

As in the [run reference cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/run_reference.json), save `str(run.reference())` after acceptance. In Rust use `run.reference().to_string()`. Reopen later with `world.reopen(saved)` in Python or `world.reopen(&saved.parse::<RunReference>()?)?` in Rust. Await network calls as for `lookup` in async code. Creating and parsing the reference works offline.

- The format is `paper@1:<run ID>:<receipt digest>`. The run ID uses 1–80 ASCII letters, digits, underscores or hyphens and starts with a letter or digit. The digest consists of 64 lowercase hexadecimal characters representing SHA-256 over the full canonical receipt in UTF-8. Sort all object keys by Unicode code point and preserve array order. Use compact JSON without spaces at separators, non-ASCII escapes or a trailing newline. The abbreviated receipt in the example tests encoding only.
- Malformed references return `invalid_input` before connecting. A valid reference requests a single lookup by run ID with the current project and subject. The receipt rules above apply to revoked access and absent runs. A receipt with that run ID but a different digest stops with `recovery_required`. A match returns a handle containing the current observation.
- Keep the reference private. It carries no authority, full plan, connection information or credentials. Reopening does not read or write local files for pending requests, fall back to the request ID or automatically submit, resume or withdraw. Recover by request ID first if the reply never arrived.

### Reading decisions and command holds separately

`summary()` describes the observed prefix of a [recording](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/first_result.json). Row numbers start at one and include automatic events. Reading the same request again does not advance it.

- `decisions` counts attempts. `seq`, `intent` and `width_ticks` belong to the first attempt. `valid_decisions` excludes `unavailable`. An empty bid set, keeping an order and withdrawing are all valid decisions. Skipped duplicates and unconfirmed bars count toward neither total.
- `first_decision` gives the first valid decision's `row`, `automatic`, `event` (type and three times, market and sequence when present), `intent` and its output fields. The triggering market and order market can differ. For example, row 2 sets a target of 8 on a finalized bar even when the command lacks a quote. The existing `first_valid` gives [market, sequence, row] for the first valid quote decision without a command hold.
- `first_input_hold` gives the first unavailable required input's `row`, `reason` and `missing_end_ms`. A stop during history preparation has no row and gives the first missing close. Keep single-market alignment waits in `preparation`. Count the first such row as an input hold only in the absence of both valid decisions and other holds. A decision handling an optional absence has no input hold. `input_ready` is false for any input hold in the interval, true for decisions without one and unknown in the absence of both.
- `first_command_hold` gives the first `row` and `reason` for a blocked plan or admission after a valid decision. `hold_row` and `hold` keep the earlier of the two holds. Absent first records are `null`. Read the trace for subsequent recovery and cancellation confirmation. The first hold cannot establish current outstanding quantity.
- `next` prioritizes world instructions and withdrawal obligations. For a command hold, reconcile order and quote evidence and remaining obligations. When there is also an input hold, inspect it as well. A pending cancellation or absent command quote alone cannot warrant supplying more strategy data or resubmitting. Reading conveys no order or approval rights.

For [two markets with independent outputs](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/aligned_outputs.json), alignment at row 1 counts as preparation even as primary-only state advances. Row 3 has the first valid decision. The first input hold is the missing bar at row 5. The first command hold is a pending cancel at row 14. The review fails evaluation. Appending only a matching quote pair to the first three rows yields a candidate. Neither review grants execution authority.

<a id="summary-observations"></a>

### Check the first attempt and observed interval

For both evaluation and simulation in the [summary cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/summary_observations.json), check the receipt, rows and summary in the same response for partial and complete runs.

- `requested` matches the requested placement in the receipt. `placement` matches the plan's choice. For example, a request for `auto` resolved to `local` must preserve both values in their respective fields.
- `seq`, `intent` and `width_ticks` give the original event sequence, intent and observed width in ticks on the first attempt. All three are `null` without an attempt. If the attempt lacks a sequence or width, that field is `null`. A width is an unsigned 64-bit integer. `interval_ms` pairs the **receipt** times on the first and last nonautomatic rows. It is `null` without such rows. Include explicit timers.
- When waiting for `alignment`, `positions` lists two-element arrays containing a [recorded comparison name](#recorded-comparison) and a positive unsigned 64-bit sequence. A market can appear only once. Validate this shape before classifying preparation rows.
- These summary keys are required even for a null value. Numbers and booleans are distinct. Earlier `authoring@1` responses without any of `first_decision`, `valid_decisions`, `first_input_hold` and `first_command_hold` take the sequence, intent and width from the earliest judged or blocked row. A partial set of those four fields is invalid.
- Refuse contradictions with `invalid_response`. The original receipt can be used to look up the same run again. Do not repair a summary or automatically resume a run. The reader does not recompute widths from the source bars.

<a id="recording-summary"></a>

### Compare the campaign summary with the account

In the [review cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/recording_summary.json), a `world` run handle checks `summary()["recording"]` against campaign evidence in the same reply. It reads the results of [matching commands to postings](../verification/run_commands.md) and [per-strategy attribution](../architecture/portfolio.md).

- A `campaign` reply with a `posted` list requires all nine fields below. Other actions and replies without a posting list omit `recording`. An [earlier format](../verification/first_result.md) may omit the entire section. Preserve that absence and check any supplied section by the same rules. When the world gives the next action, the summary's `next` must match.
- `simulated_commands` and `simulated_fills` count simulated commands and nonduplicate simulated fills. Both are `null` when there is no simulation result. `recorded_fills`, `cancel_requests` and `cancel_confirmations` count `fill`, `cancel` and `released` entries for this run. Match each fill and cancellation confirmation to an earlier request and its event. Count a notice only once. A cancellation request alone leaves the reservation in place.
- `account_reserved_lots` is the buy reservation across the entire account. Compare the account summary with the book and outstanding quantities. Only when the run has an assigned slot, the run is complete and the account has reconciled does `confirmed_slot_net` report that slot's realized plus unrealized amounts less costs. Until then it is `null`. Never substitute the account total or another slot's value. Check reconciliation again on each read.
- `exclusion_estimate` and `venue_responses` are unmeasured and stay `null`. Counts and quantities are nonnegative integers. Attributed amounts may be negative, zero or positive. Missing fields and flags are distinct from numbers. Reject inconsistent replies with `invalid_response`. The original run remains readable. Reads never advance a review, recording or order.

## Beyond templates

For a window change alone use `maker.window(30)` in Python or `maker.window(30)?` in Rust. Keep the original declaration intact. The following builds the same variant directly from inputs.

Change just the count of closed minute bars in B from 60 to 30. Each quote on `q` triggers evaluation. `lots` and `ticks` supply units. The managed scope of `full` is a single buy slot on X. Infer the scope of the empty set from the same output declaration. If ambiguous, require explicit markets and managed slots.

Put the remaining blocks in order in one declaration function. Python checks constructors in module scope, so put `from qmtl import Full, Missing, Observed, Ticks, operation` at the top of the file. In Rust import `use qmtl::{Observed, Result, Strategy};` at module scope and pass the `registry` from `world.registry()?` to that function. The example world already has `desk.half_edge` and `desk.confirm_bid`. Register the last block’s `watch` in the same session using `world.register(watch)` in Python or `world.register(watch)?` in Rust. In Python call the declaration function and register the operation before leaving the `with` block above. Export the 15 declarations without requesting more evaluations.

```python
from qmtl import bid, full, inventory, lots, minutes, on, quote, ticks

q = quote("X")
width = minutes("X").closed(30).range_ticks()
ok = (q.ask - q.bid >= ticks(5)) & (width <= ticks(12)) & (inventory("X") + lots(1) <= lots(2))
maker30 = on(q).choose(ok, full(bid("buy", q.bid, lots(1))), full())
```

```rust
use qmtl::{bid, full, inventory, lots, minutes, on, quote, ticks};

let q = quote("X")?;
let width = minutes("X")?.closed(30)?.range_ticks();
let ok = (q.ask() - q.bid()).ge(ticks(5))
    & width.le(ticks(12))
    & (inventory("X")? + lots(1)).le(lots(2));
let maker30 = on(&q).choose(ok.clone(), full([bid("buy", q.bid(), lots(1))?]), full([]))?;
```

`on`, `choose` and operators build immutable declarations without reading the current quote. Python diagnoses attempts to convert symbolic expressions to immediate truth values through `if`, `and` or chained comparisons and suggests alternatives. Rust checks units and result types statically where possible. Both paths revalidate dynamic inputs at the boundary.

`closed(60)` must produce the same logical graph as the template. `closed(30)` changes it. A missing bar among the required 30 makes the result unavailable. Only a valid false condition emits an empty full set, requesting [withdrawal of managed slots](../architecture/decision_algebra.md). Check inventory plus desired size against the ceiling. This decision cannot establish executable size.

### Customize just one part

A template's `expand()` returns the same public declaration. Refer to subexpressions by name, replace or combine inputs, state, triggers and outputs, and submit the result directly. The next rule bids only on two consecutive eligible quotes satisfying the condition. Duplicates and unavailable inputs preserve the previous value. Read the prior condition and store the current one for the next event.

```python
from qmtl import state

prev = state("previous", initial=False)
confirmed = (
    on(q).update(prev, ok).choose(prev.value & ok, full(bid("buy", q.bid, lots(1))), full())
)
```

```rust
use qmtl::state;

let prev = state("previous", false)?;
let confirmed = on(&q).update(&prev, &ok).choose(
    prev.value() & ok.clone(),
    full([bid("buy", q.bid(), lots(1))?]),
    full([]),
)?;
```

- Choose **events** and **lifetimes** independently. Add reevaluation on fills alone, or decide on quotes and expiry while fills update inventory only. `on(quote, fill, timer)` connects event-specific handlers. Apply a duplicate event once regardless of arrival time. Specify invalidation and withdrawal in the expiry handler.
- **Arbitrary compositions** use the same declaration interface. Reuse functions that return subgraphs for statistics, models, multiple markets and slots, scores, targets or individual orders. Both SDKs offer `op(ref, inputs, params)` and typed ports even where no shorthand exists. Export the full declaration, read it in the other SDK, edit it and resubmit. Preserve the original and identify the location and reason if a version cannot be edited losslessly.

### Editing state and output in an imported strategy

Read [assignments and output](../architecture/sdk.md) by name from `confirmed` above or the same declaration imported with Python’s `read_strategy` or Rust’s `Strategy::read`. The new `armed` records the previous state and the current condition. The buy decision uses `armed` as it stood at the start of the event. The spread test also affects only the new value. The existing five-tick test above is stricter than the added three-tick test. The [independent case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/state_edit.json) uses the range of two bars as its original condition to isolate each effect.

```python
from qmtl import choose

prev, old = confirmed.update_for("previous")
prior = confirmed.output_for("buy")
armed = state("armed", initial=False)
edited = (
    confirmed.add_update(armed, prev.value & old)
    .replace_update(prev, old & (q.ask - q.bid >= ticks(3)))
    .with_output("buy", choose(armed.value, prior, full()))
)
```

```rust
use qmtl::choose;

let (prev, old) = confirmed.update_for("previous")?;
let prior = confirmed.output_for("buy")?;
let armed = state("armed", false)?;
let edited = confirmed
    .add_update(&armed, prev.value() & old.clone())?
    .replace_update(&prev, old & (q.ask() - q.bid()).ge(ticks(3)))?
    .with_output("buy", choose(armed.value(), prior, full([])))?;
```

### Reconnecting closed-bar targets and two-market changes

First expand `Target` and `Cross` with `expand()`. Custom declarations in the [event output cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/event_outputs.json) can also reuse the earlier output as a branch. Here the original target is 8 lots at a close of at least 7 ticks. Start with a spread difference threshold of 4 ticks and a quote lifetime of 100 ms.

```python
from qmtl import Cross, Target, on_either, partial_bid

target = Target("X", 7, 8).expand()
cross = Cross("X", "Y", 4, 1, 100).expand()
bar, prior = target.closed_target()
capped = bar.target(choose(bar.close >= ticks(10), lots(3), prior))

pair, previous = cross.either_change()
x, y = pair.primary, pair.peer
rule = on_either(x, y, ttl_ms=51)
offer = partial_bid("buy", x.bid, lots(1))
revised = rule.emit(choose(x.ask - y.ask >= ticks(2), offer, previous))
```

```rust
use qmtl::{on_either, partial_bid};

let target = Strategy::target("X", 7, 8)?.expand()?;
let cross = Strategy::cross("X", "Y", 4, 1, 100)?.expand()?;
let (bar, prior) = target.closed_target()?;
let capped = bar.target(choose(bar.close().ge(ticks(10)), lots(3), prior))?;

let (pair, previous) = cross.either_change()?;
let (x, y) = (pair.primary(), pair.peer());
let rule = on_either(x, y, 51)?;
let offer = partial_bid("buy", x.bid(), lots(1))?;
let revised = rule.emit(choose((x.ask() - y.ask()).ge(ticks(2)), offer, previous))?;
```

- `closed_target()` returns the closed bar and target quantity expression for `on_close@1`. `either_change()` returns the two-market rule and partial change expression for `on_either@1`. It preserves the primary and peer in declared order and the original lifetime (Python `pair.ttl_ms`, Rust `pair.ttl_ms()`). Requesting another form returns `invalid_port` at `target` or `buy`, respectively.
- Passing the original expression to `bar.target(prior)` or `pair.emit(previous)` reproduces the expanded declaration. Edits preserve the original and derive the new input dependencies. Foreign markets, incompatible units and output scopes, and invalid lifetimes are refused before transmission. Rust rejects unit mismatches at compile time.
- [Bar revisions, receive deadlines and order scopes](../architecture/sdk.md) still apply. A zero target changes the target quantity. A partial `unchanged()` retains an existing order. Use `with_output` above to replace the full managed buy set.

### Change market inputs

On an expanded declaration, `markets()` reports the primary market followed by the peer. The primary determines event and order attribution. Without a peer, Python returns a one-element tuple and the second Rust value is `None`. A constant output with no read ports retains its roles.

Here `pair` is a rule and `revised` is a strategy with an output. Read and change roles on the new strategy `revised`.

```python
primary, peer = revised.markets()
swapped = revised.with_markets(peer, primary)
moved = confirmed.with_markets("Z")
```

```rust
let (primary, peer) = revised.markets();
let peer = peer.ok_or_else(qmtl::Failure::invalid)?;
let swapped = revised.with_markets(peer, Some(primary))?;
let moved = confirmed.with_markets("Z", None)?;
```

Map the two old names simultaneously. Read quotes, fills, closed bars and inventory in the new roles and derive ports again. Preserve same-time alignment or reaction to either arrival, receive deadlines, state names and initial values, expiry behavior, registered operations, call sharing and the order slot. A state or slot named after a market keeps its name. No observations, orders or state from an existing run are copied to the new declaration.

In the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/market_roles.json), renaming the recording as well keeps the first bid at row 3. Swapping only the roles on the same recording advances it to row 2. A different role count or two identical markets cause `unsupported_alignment`. Check identifier syntax. Both construction and import report `noncausal_input` and the offending site when an expression reads a post-hoc label (`label.*`).

### Decide with a previous quote and quantity

Remember the previous bid and the quantity to use next. The first quote produces no order. Given bids of four then five ticks, the original rule wants two lots at four ticks on its second decision. The edited rule wants five ticks. Each run owns its own state.

```python
x = quote("X")
last = state("last", ticks(0))
clip = state("clip", lots(1))
ready = last.value >= ticks(1)
prices = (
    on(x)
    .update(last, x.bid)
    .update(clip, lots(2))
    .choose(ready, full(bid("buy", last.value, clip.value)), full())
)
slot, old = prices.update_for("last")
changed = prices.replace_update(slot, old + ticks(1))
```

```rust
use qmtl::{Lots, Ticks};

let x = quote("X")?;
let last = state("last", Ticks(0))?;
let clip = state("clip", Lots(1))?;
let ready = last.value().ge(ticks(1));
let prices = on(&x)
    .update(&last, &x.bid())
    .update(&clip, &lots(2))
    .choose(
        ready,
        full([bid("buy", last.value(), clip.value())?]),
        full([]),
    )?;
let (slot, old) = prices.update_as::<Ticks>("last")?;
let changed = prices.replace_update(&slot, old + ticks(1))?;
```

Follow the [state units and recovery rules](../architecture/sdk.md). Python takes literal tick or lot expressions as initial values. Rust takes concrete values. When editing a known state type in Rust, read it with `update_as::<Ticks>`, `update_as::<Lots>` or `update_as::<bool>`. The existing `update_for` reads booleans.

### Select operations and inputs by name

Choose a reference from the [built-in operations](../architecture/sdk.md). Bind the right operand of the subtraction first and take the range over 30 bars as in the previous example.

```python
from qmtl import op

spread = op("subtractTicks@1", {"rhs": q.bid, "lhs": q.ask}, {})
width = op("rangeTicks@1", {"bars": minutes("X")}, {"count": 30})
named = on(q).choose(
    (spread >= ticks(5)) & (width <= ticks(12)), full(bid("buy", q.bid, lots(1))), full()
)
```

```rust
use qmtl::{RangeTicksV1, SubtractTicksV1, op};

let spread = op(SubtractTicksV1, [("rhs", q.bid()), ("lhs", q.ask())], [])?;
let width = op(RangeTicksV1, [("bars", minutes("X")?)], [("count", 30)])?;
let named = on(&q).choose(
    spread.ge(ticks(5)) & width.le(ticks(12)),
    full([bid("buy", q.bid(), lots(1))?]),
    full([]),
)?;
```

### Handling late finalized bars

Keep `closed(2).range_ticks()` to wait for the latest scheduled minute bar. To [allow an earlier finalized bar within a limit](../architecture/sdk.md), use `minutes("X").closed(2).allow_previous(max_age_ms=62_000).range_ticks()` in Python or `minutes("X")?.closed(2)?.allow_previous(62_000)?.range_ticks()` in Rust. Both measure the range over two consecutive bars ending at the latest finalized bar. Changing the limit changes the request. Inspect each replay row for the selected close or reason for holding.

### Using a custom operation

Ordinary Python and Rust functions returning expressions expand into the graph during authoring. A new algorithm evaluated per event uses a [registered operation](../architecture/sdk.md). For example, define a rule once in Python that halves the spread difference between two markets and rounds down toward negative infinity.

```python
@operation("desk.half_edge", version=1)
def half_edge(delta: Ticks) -> Ticks:
    return Ticks(delta.value // 2)

x, y = quote("X"), quote("Y")
x_spread, y_spread = x.ask - x.bid, y.ask - y.bid
edge = half_edge(x_spread - y_spread)
edge_rule = on(x).aligned(y).choose(edge >= ticks(0), full(bid("buy", x.bid, lots(1))), full())
```

```rust
let (x, y) = (quote("X")?, quote("Y")?);
let (x_spread, y_spread) = (x.ask() - x.bid(), y.ask() - y.bid());
let half_edge = registry.unary::<Ticks, Ticks>("desk.half_edge", 1)?;
let edge = half_edge.apply(x_spread - y_spread);
let edge_rule = on(&x).aligned(&y)?.choose(
    edge.ge(ticks(0)),
    full([bid("buy", x.bid(), lots(1))?]),
    full([]),
)?;
```

Align both markets to the same tick unit and observation policy, then check `edge >= ticks(0)`. A difference of −1 tick must yield −1 tick. Reject truncation toward zero, which would enable the bid. The Rust example refers to the same registered build. A Rust registration is also usable from Python.

The decorator creates an operation declaration. The SDK helps package dependencies and check cases for submission. The registry binds verified semantics to permitted builds. A name alone cannot authorize execution. Separate declarations from builds to inspect support and cost for local and worker paths. Register changed behavior on identical inputs under a new semantic version.

Complex strategies can register an entire event handler. It takes previous private state and permitted observations and returns next state, decisions and timer proposals as values. The SDK handles serialization and invocation. Keep an opaque function as one operation at its declared boundary. Never automatically split or share unverified internals across consumers.

When the same registered calculation feeds state and decisions, select [within-event reuse](../architecture/sdk.md) using `confirmed.share_calls()` in Python or `confirmed.share_calls()?` in Rust. In this example first include `half_edge` in `ok`. Use the original declaration to retrieve an earlier request.

### Returning state and decisions from an ordinary function

The confirmation rule above can also run as an ordinary function on each event. Choose either language. Registration and build checks work as above. `handle` passes the prior private state and **evaluated values** of the specified expressions. Ordinary `if` works inside the function.

```python
@operation("desk.confirm_bid", version=1)
def confirm_bid(previous: bool, eligible: bool, price: Ticks) -> tuple[bool, Full]:
    desired = Full.bid("buy", price, 1) if previous and eligible else Full.empty()
    return eligible, desired

native = on(q).handle(confirm_bid, state=prev, inputs=(ok, q.bid), slots=("buy",))
```

```rust
use qmtl::{Full, operation};

#[operation("desk.confirm_bid", version = 1)]
fn confirm_bid(previous: bool, eligible: bool, price: Ticks) -> Result<(bool, Full)> {
    let desired = if previous && eligible {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((eligible, desired))
}

let native = on(&q).handle(confirm_bid, &prev, (&ok, q.bid()), ["buy"])?;
```

`Full` is a value describing desired remaining sizes in managed slots. The function returns next state and decision together. The `buy` scope specified in `handle` applies even to the empty set. Consuming both outputs for an event requires one logical call. Skip calls for missing required inputs and duplicate events. To react to an absence, declare an optional input carrying the reason so the function observes that absence as a value. Propagate failure as a `Fault` of that transition.

`confirmed` and `native` have distinct graph IDs. The independent example compares decisions and state on the same inputs and initial values. Agreement on the example cannot justify sharing caches or checkpoints. Registering both implementations under the same semantic version requires verifying each against its contract.

### Breaking confirmation on absence

A missing closed bar for the previous example's `ok` condition can break a streak of confirmations. Register a handler taking an [optional input](../architecture/sdk.md). Look it up with `handler("lab.watch", 1)` on the Python registry and `observed_handler("lab.watch", 1)` on the Rust registry. Rust distinguishes `handler` for `bool` from `observed_handler` for `Observed<bool>`.

```python
@operation("lab.watch", version=1)
def watch(previous: bool, eligible: Observed[bool], price: Ticks) -> tuple[bool, Full]:
    if isinstance(eligible, Missing):
        return False, Full.empty()
    ok = eligible.value
    desired = Full.bid("buy", price, 1) if previous and ok else Full.empty()
    return ok, desired

observed = on(q).handle(watch, state=prev, inputs=(ok, q.bid), slots=("buy",))
```

```rust
#[operation("lab.watch", version = 1)]
fn watch(previous: bool, eligible: Observed<bool>, price: Ticks) -> Result<(bool, Full)> {
    let Observed::Ready(ok) = eligible else {
        return Ok((false, Full::empty()));
    };
    let desired = if previous && ok {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((ok, desired))
}

let observed = on(&q).handle(watch, &prev, (&ok, q.bid()), ["buy"])?;
```

Holding a decision differs from issuing an empty full set. Quote 43 in the [independent example](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/optional_input.json) exceeds the age limit by 1ms. Check the first change in the call arguments and cancellation request there.

## Follow a run through recovery

In the example's `day1@7` the 60-bar range is 13 ticks and the 30-bar range is 12. The first difference in `trace()` is quote 41. The template emits an empty full set. The 30-bar strategy wants one lot remaining at bid 4. Adding confirmation skips duplicate 41 and first bids at 42. This evidence alone cannot establish orders, fills or P&L.

| Call | Observable behavior |
| --- | --- |
| `world.submit(...)` | On acceptance a `Run` holds the immutable receipt and lookup reference. On rejection return stage, reason, first failing location and remedies. For unknown acceptance return the request ID and lookup instructions. |
| `run.status()`, `run.wait()` | Read current state or wait read-only. For finite work wait for completion, a blocker or timeout. For ongoing work default to the first valid result. Allow a stage and deadline. Cancelling a wait or timing out leaves the run intact. |
| `run.trace()`, `run.result()` | Show input positions, rules and state per decision. Separate intent, actual commands, replies, fills and remaining obligations. Distinguish evaluation, simulation, confirmed world attribution and [estimated exclusion effects](../architecture/portfolio.md). Leave unsupported performance unmeasured. For a recording, use `lifecycle` when present to [check the evidence for nomination and application](core_loop.md). |
| `world.lookup(request_id)`, `run.resume()` | Find the original run in the same scope across sessions and languages. Explicit resumption rechecks current permissions and recovery conditions. |
| `run.withdraw()` | For recording simulation create a new withdrawal request targeting the original run. World and account stops, cancellation confirmation, approval and activation remain separate actions of their respective owners. |

When the caller omits an ID, the SDK issues one before first transmission and preserves a recoverable request reference and resolved submission. The same rules apply to explicit IDs. If recovery records for an automatic ID cannot be saved, require an explicit ID before sending. After a crash the principal must be able to find and look up pending requests in the project. Keep credentials out of references. Distinguish a new `submit` from retrying the original request. Never automatically reissue after a [lost response](../architecture/architecture.md).

Synchronous and asynchronous calls, local and remote modes, and basic and advanced interfaces share submission semantics. References remain usable after session close. If current read permission cannot be verified, never return a previous result as a fresh response.

<a id="recorded-comparison"></a>

### Locating the first differences on one recording

Use `left.compare(right)` in Python or `left.compare(&right)?` in Rust to compare `paper` evaluations and simulations read in one session. Await the same result in the asynchronous interfaces. Look up runs from another session or language by request ID in the current world. [Independent comparisons](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/trace_comparison.json) fix the following scope.

- With `trace-compare@1`, `compare` takes `world` and two run IDs in `left` and `right`. Check access to both runs and their sources and return results under one read version. The operation creates no acceptance or reference and resumes neither run. Wrong sessions or actions give `wrong_scope`. A missing feature gives `unsupported_capability`. A revoked read or incomplete recovery evidence never falls back to a saved observation.
- `left` and `right` identify each original run, request, action, graph, pinned input, row count and completion. Label commands `hypothetical` for evaluation and `simulated` for simulation. Report `different_input` without comparing rows when input fingerprints differ. Otherwise `aligned` counts only the leading rows with identical `automatic` and full `event` values, including duplicates.
- Stop at the first event mismatch or an extra row past the end of a completed side with `misaligned`. In `timeline` retain the one-based row number and both events. Stop at the end of an incomplete prefix. Report `complete` if both runs have ended with aligned rows, or `prefix` when more observations are needed. These labels describe coverage.
- The `decision`, `private` and `command` entries in `first` each show the first differing row number, event and both values. Use `null` where no difference was observed within coverage. A decision compares `judged`, `intent` and applicable market, target, bid, size, partial flag, unavailability reason and missing position. Private state compares version and values. Empty state at version zero equals absent state. Compare the entire command payload on each row. This infers no cause, fill or performance. Inspect the row in `trace()` for more inputs and calculations.
- For [named outputs](../architecture/sdk.md), compare `outputs` with the row's decision. Both SDKs apply the [same receipt checks](#observed-run-rows) to each side even with no compared rows or no first difference. At a difference, check whether the row was judged and match output names and units to each declaration. The first buy decision summary stays unchanged. [Reversing the spread operands alone](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/aligned_outputs.json) changes `basis` from 3 ticks to −3 at row 3. Private state and command remain equal.

### Checking private state at the first difference

In the [first difference cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/comparison_state.json), each side uses its own receipt. Apply the private state rules for [recorded rows](#observed-run-rows) to the entire observed prefix used for comparison, including rows after the first difference. Contradictory recorded state yields `invalid_response` even for the same run on both sides or for different inputs.

A reader with only the first difference checks the following within the aligned prefix.

- Different names or units imply different states on row one. An empty aligned prefix reports no difference. A side without state is represented only by `null`.
- A state version is at least zero and at most its row number. Version zero has exactly the declared names, units and initial values.
- Before the first difference both sides had the same state, so two reported versions can differ by at most one. If the initial values differed and the first difference comes after row one, both sides already wrote at least once to agree. At least one version must reach two when they diverge again.

Both SDKs reject a contradictory comparison with `invalid_response`. Neither fetches the remaining rows. The first difference alone cannot confirm whether an unreported row actually updated a value.

<a id="sdk-evidence"></a>

## SDK evidence

| Task | Coverage in the two installed SDKs |
| --- | --- |
| Run the authoring guide in order | [First evaluation and 15 strategy files](../verification/authoring_guide.md) |
| Find and recover a run | [World submission and lost replies](../verification/world_submission.md), [strategy exchange and private state recovery](../verification/composition.md) |
| Change conditions and state | [Closed bars, two markets and external signals](../verification/event_rules.md), [Reuse targets and partial changes](../verification/event_outputs.md), [market role edits](../verification/market_roles.md), [fills and expiry](../verification/reactions.md), [assignments and buy output](../verification/state_edit.md), [previous values in ticks and lots](../verification/amount_state.md) |
| Handle timing and absence | [Closed bar age and revisions](../verification/bar_age.md), [optional inputs and required prices](../verification/optional_input.md) |
| Connect and verify operations | [Named inputs](../verification/named_inputs.md), [registered operations and build checks](../verification/operations.md), [checking names and semantics](../verification/operation_bindings.md), [sharing a call within an event](../verification/call_sharing.md) |
| Read a first result | [Input readiness, command holds and response cost](../verification/first_result.md) |
| Why do the first attempt and the first valid decision have different sequences? | [First attempt and interval across two markets](../verification/summary_observations.md) |
| Why can a slot net differ from the reconciled account total? | [Fills, reservations and two slots](../verification/recording_summary.md) |
| Uncertain requests and original receipts | [Two stores using one ID and a lost reply](../verification/request_recovery.md) |
| A restored request ID now names another run | [Read and resume the receipted run](../verification/accepted_run.md) |
| Check a second run while a reply is withheld | [Wait for a stage and read again after timeout or cancellation](../verification/wait_deadline.md) |
| Distinguish reconciliation, recording completion and current authority | [Reject inconsistent progress and read again](../verification/run_progress.md) |
| Check evaluation and simulation commands | [The first difference between rows and lists, then a new read](../verification/run_commands.md) |
| Check events, lots and private state after the first decision | [Partial and complete results and recovery after a refusal](../verification/run_rows.md) |
| Can different seeds yield the same first row? | [Versions and the first differing state](../verification/comparison_state.md) |
| Reopen after changing sessions and languages | [Verifying a portable receipt reference and its read cost](../verification/run_reference.md) |
| Clients connecting to an existing world | [Client-only installation and four acceptance scenarios](../verification/portable_authoring.md) |
| Compare before and after submission | [Required features and their first use](../verification/feature_sites.md), [first differences on the common prefix](../verification/trace_comparison.md), [two-market review and account limits](../verification/market_review.md) |

## User acceptance tests

Check each SDK against the [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/strategy_authoring.json). See the [traceability table](../architecture/implementation_traceability.md) and verification records for the installed subset of the design.

1. Prepare the sample in a fresh project. Obtain the first evaluation result and, separately, the first blocker without CLI branching, JSON, manual request keys, test timers or operator credentials.
2. Compare graphs, decisions and rejection locations across templates, direct composition and imports from the other language. Change windows, reevaluation events, user state and operations without editing core or SDK sources.
3. Send the same strategy through replay, simulation and world review. A multi-market strategy must reach the end in a capable world. A world missing a capability must identify it and its first consumer. Check the first divergence after placement changes and restart, duplicate effects, input loss, backlog recovery and deadlines in [execution trials](../verification/replay.md).
4. Recover in the other language after a lost response. Check repeated and changed requests, read revocation and outstanding obligations. Separate user examples from installation, fault and performance tests while using the same public API.
