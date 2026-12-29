"""Validate the public shape of a read-only proposal before exposing it."""

from qmtl_runtime.recording import fingerprint


def _size(n):
    return type(n) is int and 0 < n < 2**63


def _changes(rows, snapshot):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        return False
    last = ""
    for row in rows:
        if not isinstance(row, dict) or len(row) != 3:
            return False
        slot = row.get("slot")
        if not isinstance(slot, str) or slot <= last or slot not in snapshot["slots"]:
            return False
        last = slot
        match row:
            case {"kind": "open" | "supplement", "lots": lots} if _size(lots):
                continue
            case {"kind": "cancel", "orders": list(ids)} if ids:
                if ids == sorted(o["id"] for o in snapshot["open"] if o["slot"] == slot):
                    continue
        return False
    return True


def matches(reply, snapshot, intent, previous):
    if (
        not isinstance(reply, dict)
        or reply.keys() != {"binding", "target", "plan"}
        or reply["binding"] != fingerprint([snapshot, intent])
        or (previous is not None and reply["binding"] != previous)
    ):
        return False
    target, plan = reply["target"], reply["plan"]
    kind = intent.get("kind")
    if kind in ("target", "weight"):
        if type(target) is not int or abs(target) >= 2**63 or (kind == "target" and target != intent["lots"]):
            return False
    elif target is not None or kind not in ("limit", "quotes"):
        return False
    match plan:
        case {"kind": "keep"}:
            return len(plan) == 1
        case {"kind": "reconcile", "reason": why}:
            return len(plan) == 2 and why in (
                "mixed_fill", "recovery_required", "cancel_pending", "expiry_pending", "obligation_conflict",
            )
        case {"kind": "delta", "side": "buy" | "sell", "lots": lots}:
            return len(plan) == 3 and kind != "quotes" and _size(lots)
        case {"kind": "quotes", "changes": rows}:
            return len(plan) == 2 and kind == "quotes" and _changes(rows, snapshot)
        case _:
            return False
