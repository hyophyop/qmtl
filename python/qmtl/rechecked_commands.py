"""Earlier recording evidence carried into a new instruction for the same review."""

from __future__ import annotations

from qmtl_runtime.comparison_fields import count, name, positive, same_command

from .recording_summary import same_quantity


def _after_recheck(events: list, proof: str, decision: dict) -> bool:
    """Replay only the observed phase sequence. This grants no authority."""
    if type(decision["revision"]) is not int or decision["revision"] != len(events) + 1:
        return False
    phase = "candidate"
    reconciled = False
    target = None
    for revision, event in enumerate(events, 1):
        if (
            type(event) is not dict
            or event.get("proof") != proof
            or type(event.get("revision")) is not int
            or event["revision"] != revision
        ):
            return False
        match phase, event.get("action"):
            case "candidate", ["approve", _, _, _, _]:
                phase = "approved"
            case "approved", ["activate", _]:
                phase = "committed"
            case "committed", ["apply"]:
                phase = "propagated"
            case "propagated", ["reconcile"]:
                phase, reconciled = "reconciled", True
            case (("committed" | "propagated" | "reconciled"), ["recheck", _]):
                phase, target = "committed", revision + 1
            case _:
                return False
    return (
        phase == decision["phase"]
        and reconciled
        and type(decision["target_version"]) is int
        and target == decision["target_version"]
    )


def _same_request(entry: list, item: list) -> bool:
    """The checked row supplies the market omitted from a new posting."""
    if entry[1] != item[1] or entry[2] != item[0]:
        return False
    match entry:
        case [_, "new", _, price, size]:
            return type(price) is int and type(size) is int and price == item[3] and size == item[4]
        case [_, "amend", _, target, price]:
            return target == item[2] and type(price) is int and price == item[3]
        case [_, "cancel", _, target]:
            return target == item[2]
    return False


def _notice(entry, row, requests) -> tuple[str, str] | str:
    """Return an order/fill pair or the confirmed cancellation ID."""
    _, kind, key, *fields = entry
    event = row["event"]
    if not name(key) or key != event["id"] or row["intent"] == "duplicate":
        raise ValueError("unrelated notice")
    if kind == "fill":
        target, quantity = fields
        if (
            requests.get(target) != "new"
            or event["type"] != "fill"
            or event["order"] != target
            or not positive(quantity)
            or not same_quantity(event["lots"], quantity)
        ):
            raise ValueError("invalid fill")
        return target, key
    (quantity,) = fields
    if (
        requests.get(key) != "cancel"
        or event["type"] != "cancel_final"
        or not count(quantity)
        or not same_quantity(event["cumulative"], quantity)
    ):
        raise ValueError("invalid cancellation confirmation")
    return key


def _matches_journal(rows: list, posted: list, orders: list, record: dict | None) -> bool:
    # Requests are unique across the run. A fill ID is local to its order.
    requests, fills, released = {}, set(), set()
    last = cancels = 0
    for entry in posted:
        if type(entry) is not list or len(entry) < 3:
            return False
        i, kind = entry[0], entry[1]
        if type(i) is not int or not 1 <= i <= len(rows):
            return False
        if kind == "mark":
            continue
        if kind in ("fill", "released"):
            if record is not None:
                identity = _notice(entry, rows[i - 1], requests)
                seen = fills if kind == "fill" else released
                if identity in seen:
                    return False
                seen.add(identity)
            continue
        if i <= last or len(requests) == len(orders):
            return False
        item = orders[len(requests)]
        if not same_command(rows[i - 1]["command"], item) or item[0] in requests:
            return False
        if not _same_request(entry, item):
            return False
        if record is not None and kind != "new" and requests.get(item[2]) != "new":
            return False
        requests[item[0]] = kind
        cancels += kind == "cancel"
        last = i
    if len(requests) != len(orders):
        return False
    if record is None:
        return True
    return (
        same_quantity(record["recorded_fills"], len(fills))
        and same_quantity(record["cancel_requests"], cancels)
        and same_quantity(record["cancel_confirmations"], len(released))
    )


def retained(progress: dict, record: dict | None) -> bool:
    """Check the reported journal before deciding who could have recorded its commands."""
    orders = progress["orders"]
    try:
        if "posted" in progress:
            posted = progress["posted"]
            if type(posted) is not list:
                return False
            if not _matches_journal(progress.get("rows", []), posted, orders, record):
                return False
        if not orders:
            return True
        stage, decision = progress["stage"], progress["decision"]
        if stage == "reconciled" or decision["goal"] == "stop":
            return True
        if stage not in ("committed", "propagated") or "posted" not in progress:
            return False
        events = progress["trace"]["events"]
        return type(events) is list and _after_recheck(events, progress["proof"], decision)
    except (KeyError, TypeError, ValueError):
        return False
