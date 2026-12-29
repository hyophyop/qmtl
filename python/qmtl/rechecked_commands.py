"""Earlier recording evidence carried into a new instruction for the same review."""

from __future__ import annotations

from qmtl_runtime.comparison_fields import same_command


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


def _matches_journal(rows: list, posted: list, orders: list) -> bool:
    # A mark can share a row with a request. A fill is not another request.
    seen = set()
    last = 0
    for entry in posted:
        if type(entry) is not list or len(entry) < 3:
            return False
        i, op, key = entry[:3]
        if type(i) is not int or not 1 <= i <= len(rows):
            return False
        if op in ("mark", "fill", "released"):
            continue
        if i <= last or len(seen) == len(orders):
            return False
        item = orders[len(seen)]
        if not same_command(rows[i - 1]["command"], item) or item[0] in seen:
            return False
        if op != item[1] or key != item[0]:
            return False
        # The market of a new order is on the replay row, not in the posting.
        if entry[3:] != (item[3:] if op == "new" else item[2:]):
            return False
        for number in entry[3 if op == "new" else 4 :]:
            if type(number) is not int:
                return False
        seen.add(key)
        last = i
    return len(seen) == len(orders)


def retained(progress: dict) -> bool:
    """Check the reported journal before deciding who could have recorded its commands."""
    orders = progress["orders"]
    try:
        if "posted" in progress:
            posted = progress["posted"]
            if type(posted) is not list:
                return False
            if not posted:
                return not orders
            if not _matches_journal(progress["rows"], posted, orders):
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
    except (KeyError, TypeError):
        return False
