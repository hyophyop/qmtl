"""A portable, read-only projection of a recording and its World evidence."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

from .transport import Failure, identifier, natural


def _array(value) -> list:
    if not isinstance(value, list):
        raise ValueError("missing evidence")
    return value


def _same(expected, actual) -> bool:
    """Compare decoded evidence without coercing bool, int or float."""
    if type(expected) is not type(actual):
        return False
    if isinstance(expected, dict):
        return expected.keys() == actual.keys() and all(_same(v, actual[k]) for k, v in expected.items())
    if isinstance(expected, list):
        return len(expected) == len(actual) and all(_same(a, b) for a, b in zip(expected, actual))
    return expected == actual


_REVIEW_LIMIT = 1024


def _assessment(progress: dict, hold: str | None) -> tuple[str, str]:
    """Validate the raw assessment before projecting the independent nomination."""
    history = progress["history"]
    missing = bool(_array(history["missing"]))
    simulated = progress["simulation"] is not None
    difference = progress["first_difference"]
    outcome = identifier(progress["evaluation"])
    if outcome != "candidate" and hold not in (outcome, "artifact_mismatch"):
        raise ValueError("unrelated hold")
    if hold is None and (
        outcome != "candidate" or progress["binding"]["execution"] != "paper"
        or progress["support"]["finding"] is not None
    ):
        raise ValueError("ineligible nomination")
    if difference is not None and (outcome != "different_result" or not natural(difference)):
        raise ValueError("unexpected divergence")
    if missing:
        if outcome == "missing_history" and not simulated:
            return "missing", "unconfirmed"
        raise ValueError("incomplete history")

    ready = "cut" in history
    if ready and (type(history["cut"]) is not int or not -(1 << 63) <= history["cut"] < (1 << 63)):
        raise ValueError("invalid history cut")
    match outcome:
        case "candidate" | "replay_only":
            if simulated and ready:
                return "ready", "passed"
        case "evaluation_failed" | "different_result":
            if ready and simulated == (outcome == "evaluation_failed"):
                return "ready", "failed"
        case "missing_history":
            raise ValueError("absent gap")
        case _ if not simulated:
            # Preparation or the first judgment failed before a verdict.
            return ("ready" if ready else "unconfirmed"), "unconfirmed"
    raise ValueError("unsubstantiated evaluation")


def obligations(binding: dict, account: dict, posted) -> dict | None:
    """Follow this run's reservation keys, even when other slots also have O8."""
    run, slot = identifier(binding["run"]), identifier(binding["slot"])
    if not any(m["run"] == run and m["slot"] == slot for m in _array(account["members"])):
        return None
    owned, = (natural(n) for owner, n, _ in _array(account["opening"]) if owner == slot)
    pending = account["ledger"]["outstanding"]
    # Reservation IDs belong to the account. Orders and cancellation IDs are local.
    refs = {
        identifier(row["reference"]): identifier(row["entries"][0][1])
        for row in _array(account["links"]) if row["run"] == run and row["action"] == "new"
    }
    orders = {}
    cancellations = {}
    for _, action, *values in posted:
        if action == "new":
            order = identifier(values[0])
            orders[order] = natural(pending.get(refs[order], 0))
        elif action == "fill":
            owned += natural(values[2])
        elif action == "cancel":
            cancellations[identifier(values[0])] = identifier(values[1])
        elif action == "released":
            cancellations.pop(identifier(values[0]))
    closing = set(cancellations.values())
    return dict(
        charged=natural(account["allocation"]["by_slot"][slot]),
        owned=owned,
        orders=[[key, n, key in closing] for key, n in orders.items() if n],
    )


@dataclass(frozen=True, slots=True)
class _Approval:
    revision: int
    actor: str
    maximum: int
    expires: int


@dataclass(frozen=True, slots=True)
class _Evidence:
    at: int
    generation: str
    qualified: bool

    @classmethod
    def read(cls, env: dict, previous: int) -> _Evidence:
        at = natural(env["now"])
        checks = env["owner"], env["build"], env["read"], env.get("review", True)
        if at < previous or any(type(flag) is not bool for flag in checks):
            raise ValueError("inconsistent review evidence")
        return cls(at, identifier(env["generation"]), all(checks))


class _Repair(Enum):
    CLEAR = auto()
    HELD = auto()
    HELD_FOR_RENEWAL = auto()
    RECHECK = auto()
    RENEW = auto()


def _observation(
    action: list, scope: dict, prior_cut: int, repair: _Repair,
    approval: _Approval | None, now: int, committed: bool,
) -> tuple[int, _Repair]:
    """Read only the recorded comparison. A positive tick cannot reissue a grant."""
    _, _, cut, seal, changed, continuous, qualified, reconciled, authorized = action
    checks = continuous, qualified, reconciled, authorized
    identifier(seal)
    last = ""
    for name in _array(changed):
        if identifier(name) <= last or name not in scope:
            raise ValueError("invalid changed coordinates")
        last = name
    if natural(cut) <= prior_cut or any(type(flag) is not bool for flag in checks):
        raise ValueError("invalid observation")
    renew = (
        bool(changed) or not authorized
        or repair in (_Repair.HELD_FOR_RENEWAL, _Repair.RENEW)
        or (approval is not None and now >= approval.expires)
    )
    if changed or not all(checks):
        return cut, _Repair.HELD_FOR_RENEWAL if renew else _Repair.HELD
    if approval is not None:
        if renew:
            return cut, _Repair.RENEW
        if committed and repair is not _Repair.CLEAR:
            return cut, _Repair.RECHECK
    return cut, _Repair.CLEAR


def _check_scope(progress: dict) -> None:
    review, decision = progress["review_scope"], progress["decision"]
    if (
        review["approver"] != "operator"
        or review["approver_role"] != "operator" or review["author_role"] != "author"
        or any(not _same(value, review[key]) for key, value in progress["binding"].items())
        or any(not _same(decision[key], review[key]) for key in ("maximum", "expires"))
    ):
        raise ValueError("unrelated review scope")


def _reviews(progress: dict) -> dict:
    """Check each delivery before it can be superseded by a later decision."""
    _check_scope(progress)
    events = _array(progress["trace"]["events"])
    decision = progress["decision"]
    if len(events) > _REVIEW_LIMIT + 3 or len(events) + 1 != natural(decision["revision"]):
        raise ValueError("incomplete review history")
    approval = application = scope = generation = None
    repair = _Repair.CLEAR
    at = cut = 0
    phase = "candidate" if decision["candidate_hold"] is None else "held"

    for revision, event in enumerate(events, 2):
        if natural(event["revision"]) + 1 != revision or event["proof"] != progress["proof"]:
            raise ValueError("unrelated review event")
        evidence = _Evidence.read(event["env"], at)
        at = evidence.at
        action = _array(event["action"])
        # Only withdrawal and its two acknowledgements may use the reserved tail.
        if revision > _REVIEW_LIMIT + 1 and scope is None and action[0] != "stop":
            raise ValueError("ordinary review buffer full")
        if scope is not None and action[0] not in ("apply", "reconcile"):
            raise ValueError("recording already withdrawn")
        match action:
            case ["approve", actor, account, cap, expiry]:
                if (
                    phase == "held" or actor != progress["review_scope"]["approver"]
                    or account != progress["binding"]["account"]
                    or repair is not (_Repair.CLEAR if approval is None else _Repair.RENEW)
                    or (approval is not None and cap != approval.maximum)
                ):
                    raise ValueError("unrelated approval")
                approval = _Approval(revision, actor, natural(cap), natural(expiry))
                application, phase, repair = None, "approved", _Repair.CLEAR
            case ["activate" | "recheck" as kind, actor]:
                if approval is None or actor != approval.actor or (kind == "activate") != (application is None):
                    raise ValueError("invalid activation")
                if repair is not _Repair.CLEAR and not (kind == "recheck" and repair is _Repair.RECHECK):
                    raise ValueError("unresolved observation")
                generation, repair = evidence.generation, _Repair.CLEAR
                application = dict(goal="record", committed=revision, applied=None, reconciled=None)
                phase = "committed"
            case ["stop", actor, "strategy" | "account" | "world" as level]:
                if actor != progress["review_scope"]["approver"]:
                    raise ValueError("unrelated stop")
                scope, repair = level, _Repair.CLEAR
                application = dict(goal="stop", committed=revision, applied=None, reconciled=None)
                phase = "committed"
            case ["apply"] if phase == "committed":
                application["applied"], phase = revision, "propagated"
            case ["reconcile"] if phase == "propagated":
                application["reconciled"], phase = revision, "reconciled"
            case ["tick", "operator", _, _, _, _, _, _, _]:
                cut, repair = _observation(
                    action, progress["review_scope"], cut, repair, approval, at, application is not None
                )
                continue
            case _:
                raise ValueError("invalid delivery order")

        # Ticks can report expiry and stops can drain after it. Only recording needs a grant.
        if scope is None:
            if at >= approval.expires or not evidence.qualified:
                raise ValueError("invalid recording evidence")
            if application is not None and (generation != evidence.generation or repair is not _Repair.CLEAR):
                raise ValueError("invalid recording delivery")

    # A newer owner may add a hold, but cannot erase one recorded here.
    if len(events) >= _REVIEW_LIMIT or repair is not _Repair.CLEAR:
        if decision["reason"] is None or decision["active"] is not False:
            raise ValueError("recording still restricted")
    expected = dict(
        phase=phase, scope=scope,
        reviewer=approval.actor if approval else None,
        maximum=approval.maximum if approval else None,
        expires=approval.expires if approval else None,
        target_version=application["committed"] if application else None,
        goal=application["goal"] if application else None,
        unacknowledged=phase in ("committed", "propagated"),
    )
    if any(not _same(value, decision[key]) for key, value in expected.items()):
        raise ValueError("inconsistent delivery")
    return dict(approval=approval.revision if approval else None, application=application)


def lifecycle(progress: dict) -> dict:
    """The original nomination remains distinct from today's permission."""
    binding = progress["binding"]
    finding = progress["decision"]["candidate_hold"]
    if finding is not None:
        identifier(finding)
    simulation = progress["simulation"]
    data, evaluation = _assessment(progress, finding)
    return dict(
        result=identifier(binding["assessment"]),
        data=data,
        evaluation=evaluation,
        nomination=dict(selected=finding is None, reason=finding or "eligible"),
        simulation=(
            dict(commands=len(_array(simulation["orders"])), assumed_fills=natural(simulation["new_fills"]))
            if simulation is not None else None
        ),
        **_reviews(progress),
        obligations=obligations(binding, progress["account"], _array(progress["posted"])),
    )


def matches(progress: dict) -> bool:
    if "lifecycle" not in progress:
        return True
    if progress.get("decision") is None:
        return False
    try:
        return _same(lifecycle(progress), progress["lifecycle"])
    except (AttributeError, Failure, IndexError, KeyError, TypeError, ValueError):
        return False
