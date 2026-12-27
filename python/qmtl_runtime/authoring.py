"""World planning. Resolve named data once and bind the approved execution inputs."""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import recording
from .catalog import Catalog
from .config import Settings
from .data_ref import DataRef
from .kernel import Kernel
from .permissions import Access
from .receipts import Receipt
from .requirements import history_for
from .review_capabilities import ReviewCapabilities
from .transport import Failure, decode, encode, fields, identifier


def scope(project: str, subject: str) -> str:
    return recording.fingerprint(["paper", project, subject])


def check_source(catalog: Catalog, binding: dict) -> None:
    if binding["catalog"] != catalog.origin:
        raise Failure("read_revoked", stage="data")
    try:
        catalog.select(binding["data"])
    except Failure:
        raise Failure("read_revoked", stage="data") from None


def _resolve(key, catalog: Catalog, previous: Receipt | None):
    if isinstance(key, dict):
        return {"data": None, "catalog": None, "default": False}, key
    if previous is None:
        entry = catalog.select(key)
        return {
            "data": str(entry.ref),
            "catalog": catalog.origin,
            "default": catalog.sole_default(entry),
        }, decode(entry.payload)
    # Only a unique original default can also be spelled by omission.
    binding = decode(previous.identity).get("binding", {})
    label = binding.get("data")
    if not label or not (
        key is None and binding["default"] or key in (label, DataRef.parse(label).name)
    ):
        raise Failure("request_conflict", stage="receipt")
    check_source(catalog, binding)
    return binding, decode(previous.dag)["recording"]


@dataclass(frozen=True, slots=True)
class Prepared:
    body: recording.Trial | recording.Campaign | recording.Withdrawal
    dag: bytes
    identity: bytes
    inspection: dict

    def review(self, kernel: Kernel, available: ReviewCapabilities) -> Prepared:
        campaign = self.body
        if not isinstance(campaign, recording.Campaign):
            return self
        trial = campaign.trial
        review = available.check(trial.strategy)
        inputs = self.inspection["inputs"]
        if campaign.backfill:
            prepared = kernel(
                "campaignPrepare",
                strategy=trial.strategy,
                recording=trial.recording,
                backfill=campaign.backfill,
            )
            inputs = {
                **inputs,
                "backfill": len(campaign.backfill),
                "outstanding": prepared["missing"],
            }
        return replace(self, inspection={**self.inspection, "review": review, "inputs": inputs})

    def verify(self, confirmation):
        if identifier(confirmation) != self.inspection["confirmation"]:
            raise Failure("recheck_required", stage="explain")


def prepare(
    settings: Settings,
    subject: str,
    access: Access,
    kernel: Kernel,
    catalog: Catalog,
    draft: dict,
    previous: Receipt | None,
) -> Prepared:
    if not isinstance(draft, dict):
        raise Failure("invalid_input", stage="plan")
    kind = identifier(draft.get("kind"))
    if kind == "withdraw":
        materialized = fields(draft, {"kind", "target"})
        requested = chosen = None
        source = {"data": None, "catalog": None, "default": False}
    else:
        if kind not in ("simulate", "evaluate", "campaign"):
            raise Failure("unsupported_capability", stage="action")
        if "source" not in draft or "recording" in draft:
            raise Failure("invalid_input", stage="data")
        requested = draft.get("placement")
        chosen = "local" if requested == "auto" else requested
        source, tape = _resolve(draft["source"], catalog, previous)
        materialized = {k: v for k, v in draft.items() if k != "source"}
        materialized.update(placement=chosen, recording=tape)
    body, inputs = recording.read(materialized, kernel, inspect=True)
    plan = body.plan()
    binding = {**source, "requested": requested}
    canonical = dict(world="paper", action=kind, plan=plan, binding=binding)
    identity = encode(canonical)
    if previous and previous.identity != identity:
        raise Failure("request_conflict", stage="receipt")
    if isinstance(body, recording.Trial) and not previous:
        recording.eligibility(body, settings.artifact)
    owner = scope(settings.project, subject)
    request = recording.fingerprint([owner, canonical])
    confirmation = recording.fingerprint(
        [request, access.version, settings.artifact, settings.custody, "authoring@1"]
    )
    strategy = plan.get("strategy")
    history = history_for(strategy)
    choices = [
        {
            "placement": p,
            "selected": p == chosen,
            "reason": "selected"
            if p == chosen
            else ("automatic_local" if requested == "auto" else "explicit"),
        }
        for p in ("local", "worker")
        if chosen
    ]
    if plan.get("operations") and kind != "campaign":
        for choice in choices:
            choice.update(
                kernel_exchanges=1,
                new_processes=int(choice["placement"] == "worker"),
                elapsed_ns=None,
            )
    inspection = dict(
        project=settings.project,
        world="paper",
        scope=owner,
        action=kind,
        identity=request,
        confirmation=confirmation,
        graph=recording.graph(plan),
        plan=plan,
        binding=binding,
        inputs=inputs,
        build=settings.artifact,
        history=history,
        read_version=access.version,
        placements=choices,
        requires=["read", kind],
        trade=False,
    )
    # Keep the original form in the SDK's durable request. Forward only
    # the compact graph recognized by the checker to the execution owner.
    # The owner parses it again and compares its plan to the sealed identity.
    if strategy and strategy["ir"] == 2 and draft["strategy"].get("ir") == 3:
        materialized["strategy"] = strategy
    return Prepared(body, encode(materialized), identity, inspection)


def _recording(progress: dict) -> dict:
    """Run postings are distinct from the simulated path and the whole account."""
    simulation = progress["simulation"]
    posted = progress["posted"]
    account = progress["account"]
    ledger = account["ledger"]
    slot = next(
        (m["slot"] for m in account["members"] if m["run"] == progress["binding"]["run"]),
        None,
    )
    confirmed = slot is not None and progress["complete"] and ledger["reconciled"]
    return dict(
        simulated_commands=len(simulation["orders"]) if simulation else None,
        simulated_fills=simulation["new_fills"] if simulation else None,
        recorded_fills=sum(entry[1] == "fill" for entry in posted),
        cancel_requests=sum(entry[1] == "cancel" for entry in posted),
        cancel_confirmations=sum(entry[1] == "released" for entry in posted),
        account_reserved_lots=account["summary"][2],
        confirmed_slot_net=ledger["by_owner"][slot][-1] if confirmed else None,
        exclusion_estimate=None,
        venue_responses=None,
    )


def _first_decision(row, index):
    event = row["event"]
    return dict(
        row=index,
        automatic=row["automatic"],
        event={k: event[k] for k in ("type", "at", "market", "seq") if k in event},
        **{k: row[k] for k in ("intent", "market", "target", "bid", "lots", "partial") if k in row},
    )


def _observations(rows, missing):
    """Summarize an observed prefix, keeping strategy and planner outcomes independent."""
    preparation = []
    first = first_valid = decision = command = None
    attempts = valid = duplicates = 0
    start = end = None
    unavailable = (
        dict(row=None, reason="closed.minute", missing_end_ms=missing[0]) if missing else None
    )
    for index, row in enumerate(rows, 1):
        event = row["event"]
        if not row["automatic"]:
            end = event["at"][1]
            if start is None:
                start = end
        intent = row["intent"]
        if not row["judged"]:
            duplicates += intent == "duplicate"
            continue
        attempts += 1
        if first is None:
            first = row
        if intent == "unavailable":
            if row["reason"] == "alignment" and len(row["positions"]) == 1:
                preparation.append(index)
            elif unavailable is None:
                unavailable = dict(row=index, reason=row["reason"], missing_end_ms=row["missing"])
            continue

        valid += 1
        if decision is None:
            decision = _first_decision(row, index)
        if blocked := row.get("blocked"):
            if command is None:
                command = dict(row=index, reason=blocked)
        elif first_valid is None and event["type"] == "quote":
            first_valid = [event["market"], event["seq"], index]

    if preparation and not valid and unavailable is None:
        unavailable = dict(row=preparation[0], reason="alignment", missing_end_ms=None)
    hold = unavailable
    if command and (hold is None or command["row"] < (hold["row"] or 0)):
        hold = command
    return dict(
        interval_ms=[start, end] if start is not None else None,
        rows=len(rows),
        decisions=attempts,
        valid_decisions=valid,
        duplicates=duplicates,
        seq=first["event"].get("seq") if first else None,
        intent=first["intent"] if first else None,
        width_ticks=first.get("width") if first else None,
        preparation=preparation,
        first_valid=first_valid,
        first_decision=decision,
        first_input_hold=unavailable,
        first_command_hold=command,
        input_ready=unavailable is None if attempts or unavailable else None,
        hold_row=hold["row"] if hold else None,
        hold=hold["reason"] if hold else None,
        missing_end_ms=hold.get("missing_end_ms") if hold else None,
    )


def _guidance(action, status, observations):
    if status:
        return status
    if action == "withdraw":
        return "Reconcile the remaining obligations of the original simulation."
    missing = observations["first_input_hold"]
    if observations["first_command_hold"]:
        message = (
            "Review the held command and reconcile quote, order and outstanding obligation records."
        )
        return message + " Check the missing strategy input too." if missing else message
    if missing:
        return "Inspect the missing strategy input and its timing before another evaluation."
    return "Inspect the trace before choosing another action."


def summary(receipt: dict, progress: dict) -> dict:
    action = receipt["action"]
    observations = _observations(
        progress.get("rows", []), progress.get("history", {}).get("missing")
    )
    return dict(
        request_id=receipt["request_id"],
        run=receipt["run"],
        world=receipt["world"],
        action=action,
        data=receipt["binding"]["data"],
        requested=receipt["binding"]["requested"],
        placement=receipt["plan"].get("placement"),
        **observations,
        commands=len(progress.get("orders", [])),
        **(
            {"recording": _recording(progress)}
            if action == "campaign" and "posted" in progress
            else {}
        ),
        hypothetical=len(progress.get("hypothetical", [])),
        measured_pnl=None,
        live=False,
        state=progress["state"],
        stage=progress["stage"],
        complete=progress["complete"],
        next=_guidance(action, progress.get("next"), observations),
    )
