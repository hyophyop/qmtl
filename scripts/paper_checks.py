"""Check installed declarative SDKs and recorded results against hand-written cases."""

from copy import deepcopy
import json

from .sdk_conformance import emit
from .policy_cases import exercise
from .strategy_cases import (
    DATA,
    DEFINITIONS,
    EXPECTED,
    REPLAY,
    assert_replay,
    bar_case,
    check_standing,
    cross_case,
    standing_case,
    main_case,
    modified,
    registered,
    signal_case,
)


def command(install, sdk):
    return (
        [install.tools / "python", "strategies.py"]
        if sdk == "qmtl"
        else [install.tools / "qmtl-strategies"]
    )


def check_b1(progress):
    assert progress["complete"] and progress["stage"] == "reconciled", progress.get("state")
    assert progress["trading"] is False
    return assert_replay(
        {"state": progress["snapshot"], "rows": progress["rows"]}, EXPECTED["minimum_5"]
    )


def typed_client(install, sdk, mode, target):
    tape = install.root / "recording.json"
    tape.write_text(json.dumps(main_case()))
    result = install.invoke([*command(install, sdk), mode, target, tape, "B1", "typed"])
    assert result["definition"] == DEFINITIONS["B1"]
    rows = check_b1(result["local"]["progress"])
    for path in ("evaluation", "worker", "resumed", "after"):
        assert check_b1(result[path]["progress"]) == rows
    assert result["evaluation"]["progress"]["orders"] == []
    assert result["resumed"]["receipt"] == result["local"]["receipt"]
    assert result["withdrawal"]["progress"]["complete"] and not result["after"]["progress"]["allowed"]
    assert sorted(result["elapsed_us"]) == result["elapsed_us"]
    emit(sdk=sdk, stage="typed_paper", path=mode, elapsed_us=result["elapsed_us"])


def verify_paper(install, c, mode):
    counts = exercise(c.operate)
    emit(sdk=c.sdk, mode=mode, stage="operator_checks", cases=counts)
    # Obtain the definitions from the installed native example in each language.
    # They receive no fixture. Compare declarations before giving them recordings.
    decl = install.invoke([*command(install, c.sdk), "declare"])
    assert decl == {**DEFINITIONS, "registered": registered()}

    def trial(definition, recording, placement="local", action="simulate"):
        return dict(
            kind=action,
            strategy=definition,
            recording=recording,
            placement=placement,
            latency="exploratory",
            artifact="current",
        )

    def submit(req, data, expect=None):
        return c.call("submit", request_id=req, world="paper", dag=data, expect=expect)

    def run(req, name, data):
        a = submit(req + "-local", trial(decl[name], data))
        b = submit(req + "-worker", trial(decl[name], data, "worker"))
        assert a["receipt"]["graph"] == b["receipt"]["graph"]
        for res, place in ((a, "local"), (b, "worker")):
            progress = res["progress"]
            assert progress["complete"] and not progress["trading"]
            assert progress["execution"]["placement"] == place
            assert progress["execution"]["graph"] == res["receipt"]["graph"]
            assert progress["execution"]["writer"][2] == res["receipt"]["run"]
            assert res["grant"]["domain"] == "recording" and not res["grant"]["trade"]
            assert res["receipt"]["artifact"] == progress["execution"]["build"]
        assert a["progress"]["rows"] == b["progress"]["rows"]
        assert a["progress"]["snapshot"] == b["progress"]["snapshot"]
        return a["progress"]

    rows = check_b1(run("B1", "B1", main_case()))
    base = trial(decl["B1"], main_case())
    copy = deepcopy(base)
    copy["strategy"]["ports"].reverse()
    assert submit("B1-local", copy)["progress"]["rows"] == rows
    copy["strategy"]["decision"]["minimum"] = REPLAY["changed_minimum"]
    submit("B1-local", copy, "request_conflict")
    changed = submit("changed", copy)["progress"]
    assert_replay({"state": changed["snapshot"], "rows": changed["rows"]}, EXPECTED["minimum_6"])
    assert (
        next(a["event"]["seq"] for a, b in zip(rows, changed["rows"]) if a["intent"] != b["intent"])
        == EXPECTED["minimum_6"]["first_difference"]
    )
    tape = main_case()
    tape["events"].pop()
    ordinary = run("B", "B", tape)
    assert [r["intent"] for r in ordinary["rows"][:4]] == EXPECTED["B"]["intents"]
    assert ordinary["snapshot"]["inventory"] == EXPECTED["B"]["inventory"]
    bars = run("A", "A", bar_case())["rows"]
    assert [r.get("target", r["intent"]) for r in bars] == EXPECTED["bar"]
    for i, order in enumerate(DATA["cross"]["orders"]):
        cross = run(f"M{i}", "M", cross_case(order))["rows"]
        assert [r["intent"] for r in cross[2:4]] == EXPECTED["cross"]["updates"][i]
        assert cross[-1]["intent"] == EXPECTED["cross"]["late"]
        assert sum(r["command"] is not None for r in cross) == EXPECTED["cross"]["proposals"][i]
    open_y = run("M-carry", "M", standing_case())
    check_standing(open_y["rows"])
    check_standing(run("M-limited", "M", standing_case(True))["rows"], confined=True)
    slots = open_y["execution"]["market_slots"]
    assert [row["market"] for row in slots] == decl["M"]["markets"]
    assert slots[0]["owner"] != slots[1]["owner"] and slots[0]["account"] == slots[1]["account"]
    assert [row["propose"] for row in slots] == [True, False]
    for i, ticks in enumerate(DATA["signal_ticks"]):
        result = run(f"registered{i}", "registered", signal_case(ticks))
        assert result["rows"][-1]["intent"] == EXPECTED["registered"][i]
    for variant, code in zip(DATA["variants"], EXPECTED["errors"], strict=True):
        invalid = deepcopy(base)
        if variant[0] == "bind":
            invalid["artifact"] = variant[-1]
        elif variant[0] == "state":
            invalid["recording"]["schema"] = variant[-1]
        else:
            invalid["strategy"] = modified(decl["B1"], variant)
        submit("invalid", invalid, code)
    submit("unsupported", {**base, "latency": "required"}, "unqualified")
    c.operate("hold_stage", service="dag", stage="first_record")
    partial = submit("paper-restart", base)
    assert partial["progress"]["stage"] == "propagated"
    assert partial["progress"]["orders"] == EXPECTED["minimum_5"]["commands"]
    for req, name, tape in [
        ("M-restart", "M", standing_case()),
        ("registered-restart", "registered", signal_case(0)),
    ]:
        held = submit(req, trial(decl[name], tape, "worker"))
        assert len(held["progress"]["orders"]) == 1
    c.operate("crash", service="dag")
    c.operate("start", service="dag")
    restored = c.call("resume", request_id="M-restart")
    assert restored["progress"]["rows"] == open_y["rows"]
    assert restored["progress"]["orders"] == EXPECTED["standing"]["commands"]
    again = c.call("resume", request_id="registered-restart")
    assert again["progress"]["complete"] and len(again["progress"]["orders"]) == 1
    assert again["progress"]["rows"] == run("registered-after", "registered", signal_case(0))["rows"]
    target = partial["receipt"]["run"]
    prior = c.call("trace", run=target)
    assert prior["progress"]["rows"] == rows[:1]
    after = c.call("resume", run=target)
    assert after["receipt"] == partial["receipt"] and check_b1(after["progress"]) == rows
    stopped = submit("paper-stop", dict(kind="withdraw", target=target))
    assert stopped["progress"]["stage"] == "reconciled"
    assert not submit("paper-restart", base)["progress"]["allowed"]
    emit(
        stage="strategy",
        sdk=c.sdk,
        mode=mode,
        definitions=list(decl),
        negative=len(DATA["variants"]),
        restart=len(after["progress"]["orders"]),
        artifact=after["receipt"]["artifact"],
    )
    return rows
