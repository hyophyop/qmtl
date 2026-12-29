"""Independent checks shared by the installed and in-tree recording scenarios."""

from .campaign_cases import validate
from .dispatch_cases import case

SCENARIO, WANT = case("world_lifecycle")


def check_trial(progress, name):
    index = SCENARIO["trials"].index(name)
    trail = progress["lifecycle"]
    assert trail["result"] == progress["binding"]["assessment"]
    choice = trail["nomination"]
    values = [
        trail["data"], trail["evaluation"], choice["selected"], choice["reason"],
        trail["simulation"] is not None,
    ]
    assert values == WANT["trials"][index], (name, dict(zip(WANT["columns"], values, strict=True)))


def check_stage(response, index):
    p = validate(response)
    check_trial(p, "normal")
    stage = SCENARIO["sequence"][index]
    trail = p["lifecycle"]
    assert trail["simulation"] == WANT["simulation"]
    assert len(p["orders"]) == WANT["posted_orders"][index], (index, stage, p["orders"])
    assert trail["approval"] == WANT["approval"][index]
    events = {e["revision"] + 1: e for e in p["trace"]["events"]}
    if trail["approval"]:
        approved = events[trail["approval"]]
        assert approved["action"] == [
            "approve", "operator", SCENARIO["account"], SCENARIO["limit"], p["decision"]["expires"]
        ]
        assert approved["proof"] == p["proof"]
    current = trail["application"]
    link = None
    if current:
        link = [current[k] for k in ("goal", "committed", "applied", "reconciled")]
        actions = ("activate" if link[0] == "record" else "stop", "apply", "reconcile")
        for rev, action in zip(link[1:], actions, strict=True):
            if rev is not None:
                event = events[rev]
                assert event["action"][0] == action and event["proof"] == p["proof"]
                assert event["env"]["now"] > 0
    assert link == WANT["application"][index], (stage, link)
    book = trail["obligations"]
    actual = None
    if book is not None:
        outstanding = sum(n for _, n, _ in book["orders"])
        actual = [book["charged"], book["owned"], outstanding]
        assert book["orders"] == ([WANT["outstanding"]] if outstanding else [])
    assert actual == WANT["obligations"][index], (stage, actual)
    return p
