"""Deployment evidence is scoped to the producing build, not to a strategy name."""

from __future__ import annotations

from dataclasses import dataclass

from .action_reference import ACTION_SAMPLE, FIELDS, REFERENCE


@dataclass(frozen=True, slots=True)
class Compliance:
    # Columns have different meanings. Completing a socket write does not
    # establish whether a venue applied it or remote durable recovery works.
    required: int
    unissued: int
    pending: int
    late: int
    recorded: bool
    socket: bool
    recoverable: str | None
    bound: bool

    def hold(self, failure: str) -> str | None:
        if not self.bound:
            return "unmatched_scope"
        if self.required <= 0 or not self.recorded:
            return "missing_record"
        if self.unissued or self.pending or not self.socket:
            return "incomplete_dispatch"
        if self.late:
            return "deadline_exceeded"
        if self.recoverable not in ("process", "host") or (
            failure == "host" and self.recoverable != "host"
        ):
            return "unverified_recovery"
        return None


def qualification(plan: dict, build: str, mode: str, actual: dict) -> dict:
    load = plan["load"]
    failure = load["failure"]
    claim = "required" if plan["latency"] == "required" or failure == "host" else "exploratory"
    # The packaged samples came from a different path and revision. They can
    # explain a refusal. They must never be converted to a current permit.
    evidence = Compliance(0, 0, 0, 0, False, False, None, False)
    why = evidence.hold(failure)
    return {
        "requested": claim,
        "scope": {
            "build": build,
            "mode": mode,
            "placement": plan["placement"],
            "observed": actual,
            **load,
        },
        "supported": "exploratory",
        "finding": "unqualified" if claim == "required" and why else None,
        "reasons": ([why] if why else []) + (["unverified_host"] if failure == "host" else []),
        "current": {
            "record": "world_journal",
            "recovery": "retained_directory",
            "socket": None,
            "external_effect": None,
            "measured_actions": None,
            "qualified": False,
        },
        "reference": {
            "source": "https://github.com/hyophyop/qmtl/blob/276cfb1a/verification/m5-actions/observed.json",
            "build": "6b50afc6",
            "sample": ACTION_SAMPLE,
            "scope": "synthetic_wall_clock_single_host",
            "fields": FIELDS,
            "batches": REFERENCE,
            "units": "ns",
            "matches_current": False,
            "rules": {
                "new": 5000,
                "cancel": 5000,
                "amend": 5000,
                "replace": 8000,
                "hedge": 5000,
                "none": 5000,
                "reject": 5000,
            },
            "budget_unit": "us",
            "block_class": "withdrawn",
            "external_effect": None,
        },
        "owner": "operator",
        "revalidate": [
            "same_build_mode_and_graph",
            "same_feed_market_limit_rules",
            "same_burst_and_failure",
            "include_record_and_logging",
            "all_required_actions",
            "reconcile_after_loss",
        ],
    }
