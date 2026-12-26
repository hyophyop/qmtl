"""Predeclared synthetic account experiments. No transport or wall clock."""

from __future__ import annotations

from dataclasses import dataclass

from .dispatch_cases import (
    amend,
    cancel,
    case,
    config,
    fact,
    grant,
    quote,
    request,
    reserve,
    revoke,
    send,
    trade,
)
from .dispatch_trial import same

DATA, EXPECTED = case("account_actions")


@dataclass(frozen=True)
class Interval:
    action: str
    start: str
    finish: str
    commands: tuple[str, ...] = ()


@dataclass(frozen=True)
class Episode:
    name: str
    config: dict
    events: tuple[tuple[str, dict], ...]
    intervals: tuple[Interval, ...]


def order(role):
    name, market, n, price = DATA[role]
    return request(name, n, market=market, price=price)


def episode(name: str) -> Episode:
    settings = config(DATA["paths"][name])
    o, r, h, b = map(order, ("initial", "replacement", "hedge", "competitor"))
    c = DATA["cancel"]
    m, ticks = DATA["amend"]
    matched, count, repeat = DATA["fill"]
    if repeat != 2:
        raise ValueError("This schedule uses two notifications")
    events = [
        ("admit", grant(o)),
        ("reduce", grant(o, action="cancel")),
        ("admitY", grant(h)),
        ("Y", quote(market="Y")),
        ("X", quote()),
        ("reserve", reserve(o)),
        ("open", send(o, t=3)),
        ("accepted", fact(4, "accepted", order=o["id"], post_only=True)),
        ("decision", fact(10, "target", order=o["id"], goal=o["quantity"])),
        ("stale", reserve(b, 12, 2)),
        ("retry", reserve(b, 13, 3)),
    ]
    intervals = [
        Interval("new", "X", "open", ("O",)),
        Interval("none", "decision", "decision"),
        # A single contending request. The stale read and fresh refusal share one start.
        Interval("reject", "stale", "retry"),
    ]
    cancel_final = fact(22, "cancel_final", id=c, cumulative=count)
    if name in ("overlap", "after_final"):
        current = ("day", 3)
        events += [
            ("quoteM", quote(15, 2)),
            ("amend", amend(o, 16, 3, m, ticks, source=("day", 2))),
            ("confirmM", fact(17, "amend_final", id=m)),
            ("change", quote(18, 3)),
            ("cancel", cancel(o, 18, 5, c)),
            ("early", reserve(r, 19, 6, source=current)),
        ]
        if name == "overlap":
            events.append(("replace", send(r, 19, 7, source=current)))
        events += [
            ("fill", trade(o, 20, count, matched)),
            ("duplicate", trade(o, 21, count, matched)),
            ("final", cancel_final),
        ]
        if name == "after_final":
            events += [
                ("later", reserve(r, 23, 8, source=current)),
                ("replace", send(r, 24, 9, source=current)),
            ]
        intervals += [
            Interval("amend", "quoteM", "amend", ("M",)),
            Interval("replace", "change", "replace", ("C", "R")),
        ]
    else:
        events += [("fill", trade(o, 15, count, matched)), ("offset", reserve(h, 16, 4))]
        if name == "withdrawn":
            events.append(("withdraw", revoke(h, 17)))
        events.append(("hedge", send(h, 18, 5)))
        if name == "withdrawn":
            events.append(("release", fact(18, "release", order=h["id"], epoch=1)))
            intervals.append(Interval("reject", "fill", "hedge"))
        else:
            intervals.append(Interval("hedge", "fill", "hedge", ("H",)))
        events += [
            ("duplicate", trade(o, 19, count, matched)),
            ("cancel", cancel(o, 20, 6, c)),
            ("final", cancel_final),
        ]
        intervals.append(Interval("cancel", "cancel", "cancel", ("C",)))
    return Episode(name, settings, tuple(events), tuple(intervals))


def verify(trial: Episode, frames):
    """Check independent issue IDs, reasons, fills and all specified balance cuts."""
    target = EXPECTED[trial.name]
    rows = dict(zip((k for k, _ in trial.events), frames, strict=True))
    same(target["commands"], [r["command"]["id"] for r in frames if "command" in r])
    same(EXPECTED["triggers"], [r["trigger"] for r in frames if "trigger" in r])
    same(EXPECTED["competition"], [rows[k].get("reason") for k in ("stale", "retry")])
    if (
        rows["decision"]["quantity"] != EXPECTED["additional"]
        or rows["duplicate"]["result"] != "unchanged"
    ):
        raise ValueError("duplicate trigger or additional exposure")
    if trial.name == "withdrawn":
        if rows["hedge"].get("reason") != EXPECTED["withdrawal"] or rows["release"]["reserved"] != 3:
            raise ValueError("withdrawal not applied")
    if trial.name == "after_final" and rows["early"].get("reason") != EXPECTED["before_final"]:
        raise ValueError("premature reuse")
    if trial.name == "overlap" and rows["early"]["reserved"] != 9:
        raise ValueError("coexistence not reserved")
    for name, key in (
        ("cancel", "at_cancel"),
        ("fill", "at_fill"),
        ("final", "at_final"),
        (trial.events[-1][0], "end"),
    ):
        same(target[key], [rows[name][k] for k in DATA["columns"]])
    expected_blocks = {"stale", "retry"}
    if trial.name == "withdrawn":
        expected_blocks.add("hedge")
    if trial.name == "after_final":
        expected_blocks.add("early")
    actual = {k for k, r in rows.items() if "reason" in r}
    if actual != expected_blocks:
        raise ValueError((actual, expected_blocks))
    for r in frames:
        if sum(r[k] for k in ("used", "reserved", "available")) != trial.config["limit"]:
            raise ValueError("capacity mismatch")
        if r["reserved"] != sum(o["reserved"] for o in r["orders"]):
            raise ValueError("reservation mismatch")
    return rows
