"""A portable, read-only projection of a recording and its World evidence."""

from __future__ import annotations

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


def _verdict(code: str) -> str:
    # A passing replay can include an existing order that precludes nomination.
    if code in ("candidate", "replay_only"):
        return "passed"
    if code in ("evaluation_failed", "different_result"):
        return "failed"
    return "unconfirmed"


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


def _reviews(progress: dict) -> dict:
    events = progress["trace"]["events"]
    decision = progress["decision"]
    if not isinstance(events, list) or len(events) + 1 != natural(decision["revision"]):
        raise ValueError("incomplete review history")
    approval = application = None
    for revision, event in enumerate(events, 2):
        if natural(event["revision"]) + 1 != revision or event["proof"] != progress["proof"]:
            raise ValueError("unrelated review event")
        kind = event["action"][0]
        if kind == "approve":
            approval, application = revision, None
        elif kind in ("activate", "recheck", "stop"):
            goal = "stop" if kind == "stop" else "record"
            application = dict(goal=goal, committed=revision, applied=None, reconciled=None)
        elif kind in ("apply", "reconcile"):
            if application is None:
                raise ValueError("missing delivery")
            application["applied" if kind == "apply" else "reconciled"] = revision
        elif kind != "tick":
            raise ValueError("unknown review event")
    if application is None:
        if decision["target_version"] is not None or decision["goal"] is not None:
            raise ValueError("missing commitment")
    elif (
        natural(decision["target_version"]) != application["committed"]
        or decision["goal"] != application["goal"]
        or (application["applied"] is None) != (decision["phase"] == "committed")
        or (application["reconciled"] is not None) != (decision["phase"] == "reconciled")
    ):
        raise ValueError("inconsistent delivery")
    return dict(approval=approval, application=application)


def lifecycle(progress: dict) -> dict:
    """The original nomination remains distinct from today's permission."""
    binding, history = progress["binding"], progress["history"]
    finding = progress["decision"]["candidate_hold"]
    if finding is not None:
        identifier(finding)
    simulation = progress["simulation"]
    data = "ready" if "cut" in history else "unconfirmed"
    return dict(
        result=identifier(binding["assessment"]),
        data="missing" if _array(history["missing"]) else data,
        evaluation=_verdict(identifier(progress["evaluation"])),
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
