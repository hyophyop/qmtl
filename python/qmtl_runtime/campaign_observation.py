"""Bind an operator observation to one recorded proposal and its current grant."""

from __future__ import annotations

from dataclasses import dataclass

from .recording import campaign_load, fingerprint
from .transport import Failure, fields, identifier, natural

SIGNALS = ("continuous", "qualified", "ledger", "authority")
NAMES = frozenset((
    "project", "run", "world", "author", "slot", "account", "graph", "input",
    "artifact", "placement", "execution", "assessment", "model", "author_role",
    "approver", "approver_role", "custody",
))


def review_scope(file, decision: dict) -> dict:
    binding = file.evidence["binding"]
    return dict(
        binding,
        model=fingerprint([binding["graph"], binding["artifact"]]),
        author_role="author",
        approver="operator",
        approver_role="operator",
        custody=fingerprint(file.custody),
        maximum=decision["maximum"],
        expires=decision["expires"],
    )


@dataclass(frozen=True, slots=True)
class Observation:
    cut: int
    scope: dict
    signals: tuple[bool, ...]

    @classmethod
    def read(cls, body: dict) -> Observation:
        cut = natural(body["cut"])
        signals = tuple(body[name] for name in SIGNALS)
        if not cut or not all(type(flag) is bool for flag in signals):
            raise Failure("invalid_input", stage="review")
        scope = fields(body["scope"], NAMES | {"policy", "revision", "load", "maximum", "expires"})
        for name in NAMES:
            identifier(scope[name])
        campaign_load(scope["load"])
        natural(scope["revision"])
        policy = scope["policy"]
        if not isinstance(policy, str) or not 1 <= len(policy) <= 80 or not policy.isprintable():
            raise Failure("invalid_scope", stage="review")
        if scope["maximum"] is not None or scope["expires"] is not None:
            natural(scope["maximum"])
            natural(scope["expires"])
        return cls(cut, scope, signals)


def last_terms(history) -> dict:
    """Amount and expiry for comparing coordinates only, never authority."""
    for event in reversed(history):
        action = event["action"]
        if action[0] == "approve":
            return dict(maximum=action[3], expires=action[4])
    return dict(maximum=None, expires=None)


def event_action(file, decision: dict | None, choice: tuple | list) -> list:
    """The receipt keeps the observation. Only the comparison enters the replay log."""
    if choice[0] != "tick":
        return list(choice)
    action, actor, observation = choice
    # A past receipt supplies its own terms. For a new tick the last
    # approved terms are already in the verified prefix.
    expected = review_scope(file, last_terms(file.history) if decision is None else decision)
    changed = sorted(name for name in expected if observation.scope[name] != expected[name])
    return [
        action, actor, observation.cut, fingerprint(observation.scope), changed,
        *observation.signals,
    ]
