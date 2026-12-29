"""Admissible observations of finite paper runs and recording campaigns."""

from __future__ import annotations

from qmtl_runtime.comparison_fields import observation, same_command
from qmtl_runtime.private_state import continuous
from .rechecked_commands import retained

STAGES = ("accepted", "committed", "propagated", "reconciled")
_IN_FLIGHT = STAGES[:-1]
_REVIEW = ("candidate", "approved", "held")
_RESERVED = frozenset((*STAGES, *_REVIEW, "complete", "evaluation", "history_ready", "following"))
_NOT_RECORD_FAILURE = _RESERVED | {
    "withdrawn",
    "missing_approval",
    "connection_failed",
    "read_revoked",
    "unauthorized",
    "outcome_unknown",
}


def _reviewed(progress: dict, state: str, stage: str, done: bool, allowed: bool) -> bool:
    decision = progress["decision"]
    phase, goal, reason = decision["phase"], decision["goal"], decision["reason"]
    if stage != ("evaluation" if phase == "held" else phase):
        return False
    active = decision["active"]
    if active is not allowed:
        # An active world decision can outlast a failed recording attempt.
        guidance = progress.get("next")
        return (
            active is True
            and not allowed
            and phase == "reconciled"
            and goal == "record"
            and reason is None
            and not done
            and state not in _NOT_RECORD_FAILURE
            and isinstance(guidance, str)
            and bool(guidance.strip())
        )
    if reason is None:
        expected = phase
    elif reason == "missing_approval":
        if phase != "candidate":
            return False
        expected = "candidate"
    else:
        if reason in _RESERVED:
            return False
        expected = reason
    if state != expected:
        return False
    if phase in _REVIEW:
        return (
            goal is None
            and not done
            and not allowed
            and (phase == "approved" or reason is not None)
        )
    if phase not in ("committed", "propagated", "reconciled"):
        return False
    reconciled = phase == "reconciled"
    if goal == "stop":
        return reason == "withdrawn" and not allowed and done is reconciled
    return (
        goal == "record"
        and reason != "withdrawn"
        and (not done or reconciled)
        and allowed is (reconciled and reason is None)
    )


def commands_match(action: str, progress: dict) -> bool:
    """Match one ordered command per emitting row, independent of the summary counts."""
    rows = progress.get("rows", [])
    proposed = progress.get("hypothetical", [])
    recorded = progress.get("orders")
    if type(rows) is not list or type(proposed) is not list or type(recorded) is not list:
        return False
    journal, other = (proposed, recorded) if action == "evaluate" else (recorded, proposed)
    if other:
        return False
    seen = set()
    for row in rows:
        try:
            item = row["command"]
        except (TypeError, KeyError):
            return False
        if item is None:
            continue
        index = len(seen)
        if index >= len(journal) or not same_command(item, journal[index]) or item[0] in seen:
            return False
        seen.add(item[0])
    return len(seen) == len(journal)


def rows_match(receipt: dict, progress: dict) -> bool:
    if receipt["action"] not in ("evaluate", "simulate"):
        return True
    rows = progress.get("rows", [])
    if not rows:
        return True
    # The ordered journal and the state history already check commands and private values.
    for row in rows:
        if not observation(row):
            return False
        if "blocked" in row and (not isinstance(row["blocked"], str) or not row["blocked"]):
            return False
    return continuous(receipt["plan"]["strategy"], rows)


def consistent(action: str, progress: dict) -> bool:
    """The caller checks the receipt and parses the state identifier at the boundary."""
    state, stage = progress["state"], progress["stage"]
    done, allowed = progress["complete"], progress["allowed"]
    if type(done) is not bool or type(allowed) is not bool or type(stage) is not str or not stage:
        return False
    if action in ("evaluate", "simulate") and not commands_match(action, progress):
        return False
    campaign = action == "campaign"
    decision = progress.get("decision")
    if decision is not None:
        return (
            campaign
            and "phase" not in progress
            and _reviewed(progress, state, stage, done, allowed)
        )
    if "phase" in progress:
        # Gateway failures carry their diagnostic site in stage.
        return (
            progress["phase"] == "accepted"
            and (stage == "accepted" or stage not in _RESERVED)
            and state not in _RESERVED
            and not done
            and not allowed
        )
    if done:
        return not campaign and state == "complete" and stage == "reconciled"
    if stage not in _IN_FLIGHT or (campaign and stage != "accepted"):
        return False
    if state == stage:
        return not allowed or stage == "propagated"
    return state not in _RESERVED and not allowed


def evidence_matches(action: str, progress: dict, report: dict) -> bool:
    """Check typed counts and which action can own the observed commands."""
    orders = progress["orders"]
    rows = progress.get("rows", [])
    proposed = progress.get("hypothetical", [])
    if not (
        type(orders) is list
        and type(report["commands"]) is int
        and report["commands"] == len(orders)
        and type(rows) is list
        and type(report["rows"]) is int
        and report["rows"] == len(rows)
        and type(proposed) is list
        and type(report["hypothetical"]) is int
        and report["hypothetical"] == len(proposed)
    ):
        return False
    stage = progress["stage"]
    before_recording = (
        action == "withdraw"
        or "phase" in progress
        or stage == "accepted"
        or (action != "campaign" and stage == "committed")
    )
    if before_recording and (rows or orders or proposed):
        return False
    if proposed and action != "evaluate":
        return False
    if action == "campaign":
        if (
            stage == "reconciled"
            and progress.get("allowed") is False
            and progress["decision"].get("active") is True
            and report.get("next") != progress["next"]
        ):
            return False
        return retained(progress, report.get("recording"))
    return not orders or action == "simulate"
