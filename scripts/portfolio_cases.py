"""Inputs for the bounded, nontrading operator API."""

from .dispatch_cases import case


def statement_requests():
    data, _ = case("world_book")
    events = data["events"] + data["unassigned"]
    start = 0
    for version, end in enumerate(data["import"]["end_offsets"]):
        yield dict(
            op="portfolio",
            action="statement",
            id=f"batch_{version}",
            revision=version,
            source=data["import"]["source"],
            input=book_input(data, "statement", events[start:end]),
        )
        start = end


def book_input(data, domain, events):
    return {
        **{k: data[k] for k in ("scope", "cash", "capacity")},
        "opening": [],
        "domain": domain,
        "events": events,
    }


def preview(action):
    data, _ = case(
        {"rebalance": "rebalancing", "contribution": "contribution", "book": "world_book"}[action]
    )
    return dict(
        op="portfolio",
        action=action,
        input=book_input(data, "recording", data["events"]) if action == "book" else data,
    )


def inspect_statement(**options):
    data, _ = case("world_book")
    return dict(op="portfolio", action="inspect", account=data["scope"]["account"], **options)
