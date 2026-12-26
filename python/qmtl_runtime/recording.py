"""Immutable paper requests and observations. All clocks here are service evidence."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Literal

from .kernel import Kernel
from .transport import Failure, encode, fields, identifier

PAPER_ACTIONS = ("evaluate", "simulate", "withdraw")
STOPS = ("accepted", "committed", "propagated", "first_record", "reconciled")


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
        return {
            "kind": self.kind,
            "strategy": self.strategy,
            "input": fingerprint(self.recording),
            "placement": self.placement,
            "latency": self.latency,
            "artifact": self.artifact,
        }


def paper_body(raw: dict) -> bool:
    return isinstance(raw, dict) and isinstance(raw.get("kind"), str) and raw["kind"] in PAPER_ACTIONS


def parse(raw: dict, kernel: Kernel) -> Trial | Withdrawal:
    if not isinstance(raw, dict):
        raise Failure("invalid_input", stage="plan")
    kind = identifier(raw.get("kind"))
    if kind == "withdraw":
        fields(raw, {"kind", "target"})
        return Withdrawal(identifier(raw["target"]))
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
    checked = kernel("strategyPlan", strategy=raw["strategy"])
    if "rejected" in checked:
        raise Failure(checked["rejected"], stage="strategy", context={"port": checked["port"]})
    return Trial(kind, checked["logical"], recording, placement, latency, identifier(raw["artifact"]))


def eligibility(body: Trial, current: str) -> None:
    if body.artifact not in ("current", current):
        raise Failure("artifact_mismatch", stage="plan")
    if body.latency == "required":
        raise Failure(
            "unqualified",
            stage="placement",
            context={"requested": "required", "support": "exploratory", "placement": body.placement},
        )


def graph(plan: dict) -> str:
    return fingerprint(plan["strategy"] if plan["kind"] in ("evaluate", "simulate") else plan)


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


def remaining_prefix(prior: list[dict], computed: list[dict], pause: bool) -> tuple[list[dict], bool]:
    if computed[: len(prior)] != prior:
        raise Failure("recovery_required", stage="recorded_prefix")
    if pause:
        end = next((n for n, row in enumerate(computed, 1) if row["command"]), len(computed))
        return computed[len(prior) : end], True
    return computed[len(prior) :], False


def placement_plan(program: dict, plan: dict, build: str, run: str, version: int) -> dict:
    markets = program["markets"]
    operation = program["decision"]["op"]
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
                "slots": ["quotes", "signal", "timer", "positions", "bar_versions"],
            },
            {
                "step": "command",
                "site": "dag",
                "call": "record" if plan["kind"] == "simulate" else "hypothetical",
                "positions": ["ledger", "row", "command_id"],
                "external": False,
            },
        ],
    }
