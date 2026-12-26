"""Explicit events for the isolated recording executor. Times are synthetic μs."""

from __future__ import annotations

import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "contracts/fixtures"


def case(name):
    data = json.loads((FIXTURES / f"{name}.json").read_text())
    return data["input"], data["expected"]


def config(limit=10, required="process", version=1):
    return {
        "account": "cash",
        "limit": limit,
        "required": required,
        "rules": [[market, "spot", "recording", version] for market in ("X", "Y")],
    }


def request(k="O8", n=10, *, price=4, world="W1", market="X"):
    return {"id": k, "quantity": n, "price": price, "scope": [world, "B1", "cash", market]}


def fact(t, kind, **args):
    return {"at": t, "type": kind, **args}


def quote(t=1, n=1, market="X", session="day", expires=1000, reset=False):
    return fact(t, "resync" if reset else "quote", n=n, market=market, session=session, expires=expires)


def purpose(r, action):
    return [action, r["id"] if action == "cancel" else None]


def grant(
    r, t=1, action="exposure", *, expires=1000, epoch=1, bound=(1000, 0), committed=None, revision=1
):
    return fact(
        t,
        "grant",
        scope=r["scope"],
        purpose=purpose(r, action),
        epoch=epoch,
        expires=expires,
        bound=bound,
        committed=committed,
        revision=revision,
    )


def revoke(r, t, action="exposure", revision=1, committed=None):
    return fact(
        t,
        "revoke",
        scope=r["scope"],
        purpose=purpose(r, action),
        revision=revision,
        committed=t if committed is None else committed,
    )


def cut(*, epoch=1, deadline=1000, source=("day", 1), channel=True, caught_up=True):
    return dict(epoch=epoch, deadline=deadline, quote=source, channel=channel, caught_up=caught_up)


def reserve(r, t=2, version=0, **proof):
    return fact(t, "reserve", request=r, cut=cut(**proof), version=version)


def send(r, t=4, version=1, **proof):
    return fact(t, "send", command={"action": "new", "request": r}, cut=cut(**proof), version=version)


def cancel(r, t, version, k="K", **proof):
    return fact(
        t,
        "send",
        command={"action": "cancel", "id": k, "order": r["id"]},
        cut=cut(**proof),
        version=version,
    )


def amend(r, t, version, k="M", price=5, **proof):
    return fact(
        t,
        "send",
        command={"action": "amend", "id": k, "order": r["id"], "price": price},
        cut=cut(**proof),
        version=version,
    )


def trade(r, t, n=1, k="F"):
    return fact(t, "trade", order=r["id"], id=k, size=n)


def prepared(r):
    return [quote(market=r["scope"][-1]), grant(r), reserve(r)]


def record(journal, events, start=1):
    return [journal.apply(f"e{i}", e) for i, e in enumerate(events, start)]


def reference(kernel, settings, events, coverage="process"):
    return kernel(
        "accountReplay",
        config=settings,
        events=[{**x, "cut": {**x["cut"], "recorded": coverage}} if "cut" in x else x for x in events],
    )


def wait_cases():
    data, expected = case("dispatch_recovery")
    r = request(data["id"], data["size"], price=data["ticks"])

    def changes(name):
        if name == "price":
            return [quote(3, 2)]
        if name == "gap":
            return [quote(3, 3)]
        if name == "revoke":
            return [revoke(r, 3)]
        if name == "ownership":
            return [fact(3, "transfer", epoch=1)]
        if name == "limit":
            return [fact(3, "limit", size=5)]
        if name in ("skew", "unbounded"):
            return [
                grant(
                    r,
                    3,
                    bound=None if name == "unbounded" else [3, 1],
                    revision=2,
                    expires=6,
                    committed=3,
                )
            ]
        return []

    for name, reason in zip(data["changes"], expected["declined"], strict=True):
        settings = config(required="host" if name == "wrong_record" else "process")
        initial = [quote(), grant(r, expires=data["expires_us"]), reserve(r)]
        at = data["expires_us"] if name == "expire" else data["check_us"]
        attempt = send(
            r,
            at,
            deadline=data["deadline_us"],
            caught_up=name != "pending",
            channel=name != "no_channel",
        )
        yield name, settings, initial, changes(name), attempt, reason
