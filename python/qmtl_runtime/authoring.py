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


def summary(receipt: dict, progress: dict) -> dict:
    action = receipt["action"]
    plan = receipt["plan"]
    rows = progress.get("rows", [])
    first = next((r for r in rows if r.get("judged") or r.get("blocked")), None)
    source = first["event"] if first else {}
    times = [r["event"]["at"][1] for r in rows if not r.get("automatic")]
    valid, hold_row = None, None
    preparation = []
    for i, row in enumerate(rows, 1):
        event = row["event"]
        if row.get("blocked") == "alignment" and len(row["positions"]) == 1:
            preparation.append(i)
        elif row.get("intent") == "unavailable" or row.get("blocked"):
            hold_row = hold_row or i
        elif valid is None and row.get("judged") and event["type"] == "quote":
            valid = [event["market"], event["seq"], i]
    if not valid and preparation and hold_row is None:
        hold_row = preparation[0]
    hold = rows[hold_row - 1] if hold_row else None
    missing = progress.get("history", {}).get("missing", [])
    unavailable = hold is not None or bool(missing)
    following = progress.get("next")
    if not following:
        if unavailable:
            following = "Supply the missing input and submit a new evaluation."
        elif action == "withdraw":
            following = "Reconcile the remaining obligations of the original simulation."
        else:
            following = "Inspect the trace before choosing another action."
    return dict(
        request_id=receipt["request_id"],
        run=receipt["run"],
        world=receipt["world"],
        action=action,
        data=receipt["binding"]["data"],
        requested=receipt["binding"]["requested"],
        placement=plan.get("placement"),
        interval_ms=[times[0], times[-1]] if times else None,
        rows=len(rows),
        decisions=sum(bool(r.get("judged")) for r in rows),
        duplicates=sum(r.get("intent") == "duplicate" for r in rows),
        seq=source.get("seq"),
        intent=first.get("intent") if first else None,
        width_ticks=first.get("width") if first else None,
        input_ready=(not unavailable if first or missing else None),
        hold=hold.get("reason", hold.get("blocked"))
        if hold
        else ("closed.minute" if missing else None),
        preparation=preparation,
        first_valid=valid,
        hold_row=hold_row,
        missing_end_ms=hold.get("missing") if hold else (missing[0] if missing else None),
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
        next=following,
    )
