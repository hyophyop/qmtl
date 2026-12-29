"""Immutable paper requests and observations. All clocks here are service evidence."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Literal

from .kernel import Kernel
from .operation_rules import used
from .transport import Failure, encode, fields, identifier, natural

PAPER_ACTIONS = ("evaluate", "simulate", "withdraw")
STOPS = (
    "accepted",
    "committed",
    "propagated",
    "first_record",
    "first_transition",
    "first_judgment",
    "first_expiry",
    "first_call",
    "first_result",
    "reconciled",
)


def fingerprint(value) -> str:
    return hashlib.sha256(encode(value)).hexdigest()


@dataclass(frozen=True, slots=True)
class Withdrawal:
    target: str

    def plan(self) -> dict:
        return {"kind": "withdraw", "target": self.target}


@dataclass(frozen=True, slots=True)
class Trial:
    kind: Literal["evaluate", "simulate"]
    strategy: dict
    recording: dict
    placement: Literal["local", "worker"]
    latency: Literal["exploratory", "required"]
    artifact: str

    def plan(self) -> dict:
        operations = [item.binding() for item in used(self.strategy)]
        return {
            **({"operations": operations} if operations else {}),
            "kind": self.kind,
            "strategy": self.strategy,
            "input": fingerprint(self.recording),
            "placement": self.placement,
            "latency": self.latency,
            "artifact": self.artifact,
        }


@dataclass(frozen=True, slots=True)
class Campaign:
    trial: Trial
    backfill: list
    account: str
    slot: str
    execution: Literal["paper", "replay"]
    policy: str
    load: dict

    def plan(self) -> dict:
        return {
            **self.trial.plan(),
            "kind": "campaign",
            "backfill": fingerprint(self.backfill),
            "slot": self.slot,
            "account": self.account,
            "execution": self.execution,
            "policy": self.policy,
            "load": self.load,
        }


def campaign_load(value: dict) -> dict:
    load = fields(
        value,
        {"feed", "market", "sharing", "rules", "interval_ms", "burst", "failure", "budget_us"},
    )
    for name in ("feed", "market", "sharing"):
        identifier(load[name])
    if load["failure"] not in ("process", "host"):
        raise Failure("unsupported_capability", stage="campaign")
    for field in ("rules", "interval_ms", "burst"):
        if not natural(load[field]):
            raise Failure("invalid_input", stage="campaign")
    if load["budget_us"] is not None and not natural(load["budget_us"]):
        raise Failure("invalid_input", stage="campaign")
    return load


def _campaign(raw: dict, kernel: Kernel, inspect: bool) -> tuple[Campaign, dict | None]:
    extra = {"account", "slot", "execution", "policy", "load", "backfill"}
    trial_fields = {"kind", "strategy", "recording", "placement", "latency", "artifact"}
    fields(raw, extra | trial_fields)
    trial, inputs = read(
        {**{k: raw[k] for k in trial_fields}, "kind": "simulate"}, kernel, inspect=inspect
    )
    if not isinstance(trial, Trial):
        raise Failure("invalid_input", stage="campaign")
    if raw["execution"] not in ("paper", "replay") or raw["policy"] != "institutional@1":
        raise Failure("unsupported_capability", stage="campaign")
    load = campaign_load(raw["load"])
    if (load["budget_us"] is None) != (trial.latency == "exploratory"):
        raise Failure("invalid_input", stage="campaign")
    slot = identifier(raw["slot"])
    if slot in ("unassigned", "common"):
        raise Failure("invalid_scope", stage="slot")
    if not isinstance(raw["backfill"], list):
        raise Failure("invalid_input", stage="history")
    if (
        len(trial.recording["events"]) > 64
        or len(raw["backfill"]) + len(trial.recording["history"]) > 512
        or len(encode(raw)) > 256 * 1024
    ):
        raise Failure("buffer_limit", stage="campaign")
    return Campaign(
        trial,
        raw["backfill"],
        identifier(raw["account"]),
        slot,
        raw["execution"],
        raw["policy"],
        load,
    ), inputs


def paper_body(raw: dict) -> bool:
    return (
        isinstance(raw, dict)
        and isinstance(raw.get("kind"), str)
        and raw["kind"] in (*PAPER_ACTIONS, "campaign")
    )


def parse(raw: dict, kernel: Kernel) -> Trial | Withdrawal | Campaign:
    return read(raw, kernel, inspect=False)[0]


def read(
    raw: dict, kernel: Kernel, *, inspect: bool
) -> tuple[Trial | Withdrawal | Campaign, dict | None]:
    """During preflight validate the recording and the graph in one kernel call."""
    if not isinstance(raw, dict):
        raise Failure("invalid_input", stage="plan")
    kind = identifier(raw.get("kind"))
    if kind == "campaign":
        return _campaign(raw, kernel, inspect)
    if kind == "withdraw":
        fields(raw, {"kind", "target"})
        return Withdrawal(identifier(raw["target"])), None
    if kind not in ("evaluate", "simulate"):
        raise Failure("forbidden", stage="plan")
    fields(raw, {"kind", "strategy", "recording", "placement", "latency", "artifact"})
    placement, latency = raw["placement"], raw["latency"]
    if placement not in ("local", "worker") or latency not in ("exploratory", "required"):
        raise Failure("unsupported_capability", stage="placement")
    recording = fields(raw["recording"], {"config", "history", "events", "schema"})
    if type(recording["schema"]) is not int or recording["schema"] != 1:
        raise Failure("unsupported_state_version", stage="plan")
    if not isinstance(recording["events"], list) or not isinstance(recording["history"], list):
        raise Failure("invalid_input", stage="plan")
    if (
        len(recording["events"]) > 1024
        or len(recording["history"]) > 512
        or len(encode(recording)) > 512 * 1024
    ):
        raise Failure("buffer_limit", stage="plan")
    checked = (
        kernel("recordingInputs", strategy=raw["strategy"], recording=recording)
        if inspect
        else kernel("strategyPlan", strategy=raw["strategy"])
    )
    if "rejected" in checked:
        raise Failure(checked["rejected"], stage="strategy", context={"port": checked["port"]})
    trial = Trial(
        kind, checked["logical"], recording, placement, latency, identifier(raw["artifact"])
    )
    return trial, checked["inputs"] if inspect else None


def eligibility(body: Trial, current: str) -> None:
    if body.artifact not in ("current", current):
        raise Failure("artifact_mismatch", stage="plan")
    if body.latency == "required":
        raise Failure(
            "unqualified",
            stage="placement",
            context={
                "requested": "required",
                "support": "exploratory",
                "placement": body.placement,
            },
        )


def graph(plan: dict) -> str:
    if plan["kind"] == "receive":
        return fingerprint(plan["logical"])
    return fingerprint(
        plan["strategy"] if plan["kind"] in ("evaluate", "simulate", "campaign") else plan
    )


def stage_control(request: dict, *, gateway: bool) -> str | None:
    fields(request, {"op", "stage"})
    value = request["stage"]
    if value is not None and (value not in STOPS or gateway != (value == "accepted")):
        raise Failure("invalid_input", stage="rehearsal")
    return value


def accepted() -> dict:
    return {
        "state": "accepted",
        "complete": False,
        "stage": "accepted",
        "orders": [],
        "next": "Resume the original request to confirm the WorldService revision.",
        "allowed": False,
        "trading": False,
    }


def prior_owner(progress: dict) -> dict:
    immutable = {**progress, "allowed": False}
    if progress.get("complete") or progress.get("state") in ("recovery_required", "withdrawn"):
        return immutable
    return {
        **immutable,
        "state": "authority_changed",
        "next": "Inspect outstanding commitments and withdraw the old run. Submit a new simulation under current authority.",
    }


def commitments(activation: dict | None, applied: int | None, verified: bool) -> str:
    if activation is None:
        return "accepted"
    if applied != activation["version"]:
        return "committed"
    return "reconciled" if verified else "propagated"


def remaining_prefix(
    prior: list[dict], computed: list[dict], pause: str | None
) -> tuple[list[dict], bool]:
    if prior and encode(computed[: len(prior)]) != encode(prior):
        raise Failure("recovery_required", stage="recorded_prefix")
    if pause == "first_transition":
        return computed[len(prior) : 1], True
    if pause in ("first_record", "first_judgment", "first_expiry"):
        def stop(row):
            if pause == "first_expiry":
                return row["intent"] == "withdraw"
            return row["command" if pause == "first_record" else "judged"]

        end = next((n for n, row in enumerate(computed, 1) if stop(row)), len(computed))
        return computed[len(prior) : end], True
    return computed[len(prior) :], False


def placement_plan(program: dict, plan: dict, build: str, run: str, version: int) -> dict:
    markets = program["markets"]
    operation = program["decision"]["op"]
    cells = (
        ["private." + k for k, _, _ in program["decision"]["updates"]]
        if operation == "compose@1"
        else ["private." + program["decision"]["state"][0]]
        if operation == "handle@1"
        else []
    )
    return {
        "schema": 1,
        "build": build,
        "graph": graph(plan),
        "history": plan["input"],
        "placement": plan["placement"],
        "eligibility": "exploratory",
        "fault_scope": "process",
        "writer": ["paper", plan["kind"], run, markets[0], version],
        "market_slots": [
            {
                "market": market,
                "owner": ["paper", run, market, version],
                "propose": index == 0,
                "account": ["paper", run, version],
            }
            for index, market in enumerate(markets)
        ],
        "resources": ["application_order", "account", "order_slot", "authority"],
        "queue": {
            "unit": "batch",
            "capacity": 1,
            "max_events": 1024,
            "saturation": "refuse",
            "wait": "ordered_prefix_commit",
            "resume": "verified_input_and_recorded_prefix",
        },
        "stages": [
            {"step": "input", "site": "dag", "call": "batch_decode", "markets": markets},
            {
                "step": "compute",
                "site": plan["placement"],
                "call": "kernel_pipe",
                "per_event": "native",
                "depends": program["ports"],
                "triggers": program["triggers"],
                "update": "recompute" if plan["kind"] == "evaluate" else "incremental",
                "operation": operation,
                "slots": ["quotes", "signal", "timer", "positions", "bar_versions"] + cells,
                **(
                    {"operations": plan["operations"], "virtual_budget_ms": 5}
                    if "operations" in plan
                    else {}
                ),
            },
            {
                "step": "command",
                "site": "dag",
                "call": {"simulate": "record", "campaign": "reviewed_recording"}.get(
                    plan["kind"], "hypothetical"
                ),
                "positions": ["ledger", "row", "command_id"],
                "external": False,
            },
        ],
    }
