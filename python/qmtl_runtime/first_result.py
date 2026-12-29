"""A read-only projection over the recorded strategy and planner outcomes."""

from .comparison_fields import count, name, positive, project_decision, valid_row


def _first_decision(row, index):
    event = row["event"]
    output = project_decision(row)
    del output["judged"]
    return dict(
        row=index,
        automatic=row["automatic"],
        event={k: event[k] for k in ("type", "at", "market", "seq") if k in event},
        **output,
    )


def observations(rows, missing, *, legacy=False):
    """Summarize an observed prefix, keeping strategy and planner outcomes independent."""
    preparation = []
    first = first_valid = decision = command = None
    attempts = valid = duplicates = 0
    start = end = None
    unavailable = (
        dict(row=None, reason="closed.minute", missing_end_ms=missing[0]) if missing else None
    )
    for index, row in enumerate(rows, 1):
        event = row["event"]
        if not row["automatic"]:
            end = event["at"][1]
            if start is None:
                start = end
        intent = row["intent"]
        # Earlier reports also counted a hold before the first judgment.
        if first is None and (row["judged"] or (legacy and row.get("blocked"))):
            first = row
        if not row["judged"]:
            duplicates += intent == "duplicate"
            continue
        attempts += 1
        if intent == "unavailable":
            if row["reason"] == "alignment" and _preparing(row["positions"]):
                preparation.append(index)
            elif unavailable is None:
                unavailable = dict(row=index, reason=row["reason"], missing_end_ms=row["missing"])
            continue

        valid += 1
        if decision is None:
            decision = _first_decision(row, index)
        if blocked := row.get("blocked"):
            if command is None:
                command = dict(row=index, reason=blocked)
        elif first_valid is None and event["type"] == "quote":
            first_valid = [event["market"], event["seq"], index]

    if preparation and not valid and unavailable is None:
        unavailable = dict(row=preparation[0], reason="alignment", missing_end_ms=None)
    hold = unavailable
    if command and (hold is None or command["row"] < (hold["row"] or 0)):
        hold = command
    return dict(
        interval_ms=[start, end] if start is not None else None,
        rows=len(rows),
        decisions=attempts,
        valid_decisions=valid,
        duplicates=duplicates,
        seq=first["event"].get("seq") if first else None,
        intent=first["intent"] if first else None,
        width_ticks=first.get("width") if first else None,
        preparation=preparation,
        first_valid=first_valid,
        first_decision=decision,
        first_input_hold=unavailable,
        first_command_hold=command,
        input_ready=unavailable is None if attempts or unavailable else None,
        hold_row=hold["row"] if hold else None,
        hold=hold["reason"] if hold else None,
        missing_end_ms=hold.get("missing_end_ms") if hold else None,
    )


_EXTENSION = {"first_decision", "valid_decisions", "first_input_hold", "first_command_hold"}


def _contains(expected, observed):
    # Shared JSON scalars already agree in both type and value.
    for key, value in expected.items():
        actual = observed[key]
        if value is not actual and not _matches(value, actual):
            return False
    return True


def _matches(reference, observed):
    # Python compares true and 1 as equal. The wire keeps flags distinct from counts.
    if type(observed) is not type(reference):
        return False
    if isinstance(reference, dict):
        return len(reference) == len(observed) and _contains(reference, observed)
    if isinstance(reference, list):
        if len(reference) != len(observed):
            return False
        for x, y in zip(reference, observed):
            if x is not y and not _matches(x, y):
                return False
        return True
    return reference == observed


def _preparing(values):
    """Only one distinct reported market is a preparation step."""
    if not isinstance(values, list):
        raise ValueError("invalid positions")
    markets = set()
    for point in values:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("invalid position")
        market, sequence = point
        if not name(market) or market in markets or not positive(sequence):
            raise ValueError("invalid position")
        markets.add(market)
    return len(markets) == 1


def _campaign_row(row):
    return (
        type(row["judged"]) is bool
        and type(row["automatic"]) is bool
        and ("blocked" not in row or (isinstance(row["blocked"], str) and row["blocked"] != ""))
    )


def original_format(report):
    return _EXTENSION.isdisjoint(report)


def consistent(report, progress):
    """Check all new evidence together while still reading earlier authoring@1 reports."""
    legacy = original_format(report)
    rows = progress.get("rows", [])
    missing = progress.get("history", {}).get("missing", [])
    if not isinstance(rows, list) or not isinstance(missing, list):
        return False
    if missing and type(missing[0]) is not int:
        return False
    # The session already checked every evaluation and simulation row,
    # including each command and snapshot. Campaigns have a separate journal.
    campaign = report["action"] == "campaign"
    if campaign and not all(map(_campaign_row, rows)):
        return False
    try:
        expected = observations(rows, missing, legacy=legacy)
    except ValueError:
        return False
    width = expected["width_ticks"]
    if width is not None and not count(width):
        return False
    if legacy:
        keys = ("seq", "intent", "width_ticks", "interval_ms", "decisions", "duplicates")
        return all(_matches(expected[k], report[k]) for k in keys)
    if campaign:
        for k in ("first_decision", "first_input_hold", "first_command_hold"):
            point = expected[k]
            if point and point["row"] and not valid_row(rows[point["row"] - 1]):
                return False
    return _contains(expected, report)
