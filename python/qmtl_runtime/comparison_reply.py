"""Validate bounded comparison evidence against both original receipts."""

from .comparison_fields import action_of, command, decision, identity, position
from .private_state import first_difference, output_units
from .transport import Failure, fields, natural


def request(left: dict, right: dict):
    for receipt in (left, right):
        action_of(receipt)
    return dict(op="compare", world="paper", left=left["run"], right=right["run"])


def _side(value, receipt):
    expected = identity(receipt)
    fields(value, {*expected, "rows", "complete"})
    return (
        all(value[key] == v for key, v in expected.items())
        and type(value["complete"]) is bool
        and natural(value["rows"]) >= 0
    )


def _consistent(reply, left, right):
    fields(
        reply,
        {
            "left",
            "right",
            "project",
            "world",
            "read_version",
            "status",
            "aligned",
            "timeline",
            "first",
        },
    )
    a, b = reply["left"], reply["right"]
    if (
        reply["world"] != "paper"
        or reply["project"] != left["project"]
        or not natural(reply["read_version"])
        or not _side(a, left)
        or not _side(b, right)
    ):
        return False
    n = natural(reply["aligned"])
    count = min(a["rows"], b["rows"])
    first, end = fields(reply["first"], {"decision", "private", "command"}), reply["timeline"]
    if n > count:
        return False
    if a["run"] == b["run"] and (
        a != b or n != count or any(v is not None for v in first.values())
    ):
        return False
    # Declarations belong to receipts even if the aligned prefix has no differences.
    left_outputs = output_units(left["plan"]["strategy"])
    right_outputs = output_units(right["plan"]["strategy"])
    events = {}
    for key, item in first.items():
        if item is None:
            continue
        fields(item, {"row", "automatic", "event", "left", "right"})
        if not (
            0 < natural(item["row"]) <= n
            and position(item)
            and events.setdefault(item["row"], (item["automatic"], item["event"]))
            == (item["automatic"], item["event"])
            and item["left"] != item["right"]
        ):
            return False
        if key == "decision":
            if not decision(item["left"], left_outputs) or not decision(item["right"], right_outputs):
                return False
        elif key == "command" and not (command(item["left"]) and command(item["right"])):
            return False
    if n and not first_difference(
        left["plan"]["strategy"], right["plan"]["strategy"], first["private"]
    ):
        return False
    if a["input"] != b["input"]:
        return reply["status"] == "different_input" and not n and end is None
    overrun = (a["complete"] and a["rows"] < b["rows"]) or (b["complete"] and b["rows"] < a["rows"])
    if n < count or overrun:
        fields(end, {"row", "left", "right"})
        if (
            reply["status"] != "misaligned"
            or natural(end["row"]) != n + 1
            or end["left"] == end["right"]
        ):
            return False
        for key in ("left", "right"):
            point = end[key]
            if point is None:
                if reply[key]["rows"] != n or not reply[key]["complete"]:
                    return False
            elif reply[key]["rows"] <= n or not position(fields(point, {"automatic", "event"})):
                return False
        return True
    expected = "complete" if a["complete"] and b["complete"] else "prefix"
    return end is None and reply["status"] == expected


def check(reply, left, right):
    try:
        if _consistent(reply, left, right):
            return reply
    except (Failure, KeyError, TypeError, AttributeError, ValueError, IndexError):
        pass
    raise Failure("invalid_response", stage="compare")
