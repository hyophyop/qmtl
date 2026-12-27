"""Admissible observations of finite paper runs and recording campaigns."""

from __future__ import annotations

from qmtl_runtime.comparison_fields import command
from .rechecked_commands import retained

STAGES = ("accepted", "committed", "propagated", "reconciled")
_IN_FLIGHT = STAGES[:-1]
_REVIEW = ("candidate", "approved", "held")
_RESERVED = frozenset((*STAGES, *_REVIEW, "complete", "evaluation", "history_ready", "following"))


def _reviewed(decision: dict, state: str, stage: str, done: bool, allowed: bool) -> bool:
    phase, goal, reason = decision["phase"], decision["goal"], decision["reason"]
    if stage != ("evaluation" if phase == "held" else phase):
        return False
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
    if state != expected or decision["active"] is not allowed:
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
    recorded = progress.get("orders", [])
    if not all(isinstance(xs, list) for xs in (rows, proposed, recorded)):
        return False
    journal, other = (proposed, recorded) if action == "evaluate" else (recorded, proposed)
    if other:
        return False
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or "command" not in row:
            return False
        item = row["command"]
        if item is None:
            continue
        index = len(seen)
        # Compare types on both sides. Python considers True equal to one.
        if index >= len(journal) or not command(item) or not command(journal[index]):
            return False
        if item != journal[index] or item[0] in seen:
            return False
        seen.add(item[0])
    return len(seen) == len(journal)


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
            and _reviewed(decision, state, stage, done, allowed)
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
    if (
        action == "withdraw"
        or "phase" in progress
        or stage == "accepted"
        or (action != "campaign" and stage == "committed")
    ):
        return not rows and not orders and not proposed
    if proposed and action != "evaluate":
        return False
    if not orders or action == "simulate":
        return True
    # Stop decisions can retain commands recorded before the stop was committed.
    return action == "campaign" and (
        stage == "reconciled" or progress["decision"]["goal"] == "stop" or retained(progress)
    )
