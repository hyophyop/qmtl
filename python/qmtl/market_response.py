"""Check research receipts against the requested plan and the reader's current grant."""

from qmtl_runtime.market_history import EVENT_TYPES, Decision, Interruption
from qmtl_runtime.market_plan import (
    QUARANTINE,
    HistoryQuery,
    Market,
    positive,
    reception_state,
)
from qmtl_runtime.transport import encode, identifier, natural

OBSERVATIONS = ("wide", "narrow")
INTERRUPTED = (
    "disconnected",
    "restart",
    "queue_overflow",
    "permission_changed",
)


def _matches_event(row: dict, name: str, connections: int) -> bool:
    try:
        event = EVENT_TYPES[row["kind"]].parse(row["value"])
    except ValueError:  # Invalid hold reason
        return False
    if isinstance(event, Decision):
        return (event.outcome == "expired") == (event.applied_us >= event.expires_us)
    pick = event.evidence if isinstance(event, Interruption) else event
    return pick is None or (pick.quote.name == name and pick.path.connection <= connections)


def _consistent_symbol(info: dict, connected: int) -> bool:
    state = info["state"]
    usable = state in OBSERVATIONS
    if info["observable"] is not usable:
        return False
    if state == "inactive":
        return connected == 0
    if state in ("waiting_input", "expired"):
        return connected > 0
    if not usable:
        return state in INTERRUPTED or state in QUARANTINE
    natural(info["position"])
    positive(info["decision_count"])
    return (
        connected > 0
        and info.get("hold") is None
        and natural(info["expires_us"], upper=2**64 - 1) > 0
    )


def matches(receipt: dict, progress: dict, request: dict, grant: dict) -> bool:
    """Bind even partial connection status to the request that was accepted."""
    market = Market.from_plan(receipt["plan"])
    if request["op"] == "submit" and Market.parse(request["dag"]) != market:
        return False
    if request["op"] == "unsubscribe" and progress["complete"] is not True:
        return False
    groups = progress["groups"]
    if not isinstance(groups, list) or len(groups) != market.source.group_count:
        return False
    if not isinstance(progress["symbols"], dict) or set(progress["symbols"]) != set(
        market.source.symbols
    ):
        return False
    if request["op"] == "trace":
        trace = progress["trace"]
        if (
            positive(trace["plan_version"]) != 1
            or positive(trace["policy_version"]) != 1
            or positive(trace["access_version"]) != grant["version"]
            or trace["clock"] != "utc_us_monotonic_anchor"
            or encode(trace["observation"]) != encode(market.logical["observation"])
            or trace["send"] != "research_only"
        ):
            return False
        if "page" in request:
            query = HistoryQuery.parse(request["page"])
            query.check(receipt["run"], market.source)
            if not query.matches(receipt["run"], trace["page"]) or not all(
                _matches_event(row, query.name, market.source.connections)
                for row in trace["page"]["rows"]
            ):
                return False
        elif (
            not isinstance(trace["symbols"], dict)
            or trace["symbols"].keys() != progress["symbols"].keys()
        ):
            return False
    active = 0
    offline = groups[0].get("shortfall")
    if offline not in (None, "planned", "resume_required", "complete"):
        return False
    for status, group in zip(groups, market.source.groups, strict=True):
        if status["symbols"] != list(group) or status.get("shortfall") != offline:
            return False
        count = natural(status["active"], upper=market.source.connections)
        if any(not _consistent_symbol(progress["symbols"][name], count) for name in group):
            return False
        if offline is None:
            if "shortfall" in status:
                return False
            paths = status["paths"]
            if not isinstance(paths, list) or len(paths) != market.source.connections:
                return False
            for i, path in enumerate(paths, 1):
                if positive(path["connection"]) != i:
                    return False
                if path["reason"] is None:
                    positive(path["generation"])
                else:
                    identifier(path["reason"])
            if sum(path["reason"] is None for path in paths) != count:
                return False
        elif count or "paths" in status:
            return False
        active += count
    return (
        progress["trading"] is False
        and progress["new_exposure_allowed"] is False
        and progress["graph"] == receipt["graph"] == market.graph
        and progress["run"] == receipt["run"]
        and natural(progress["requested"]) == market.source.requested
        and natural(progress["active"]) == active
        and progress["state"] == reception_state(offline, active, progress["symbols"])
        and progress["complete"] is (offline == "complete")
    )
