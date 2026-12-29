"""Check installed author examples against independent inputs and observable edits."""

import json
import shutil
import sqlite3
import subprocess
from contextlib import closing
from time import perf_counter_ns

from .event_output_cases import rebound
from .portable_authoring_checks import effects
from .sdk_conformance import FIXTURES, ROOT, Installed, emit

SPEC = json.loads((FIXTURES / "authoring_guide.json").read_bytes())
DATA, WANT = SPEC["input"], SPEC["expected"]


def same(value, expected):
    # JSON boolean true must not satisfy an integer version or quantity of one.
    assert json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True)


def check_outputs(plans):
    target = plans["target"]["decision"]["output"]
    capped = plans["capped"]["decision"]["output"]
    market, threshold, quantity = DATA["target"]
    limit, replacement = DATA["cap"]
    close = ["read", market + ".close"]
    same(target, ["choose", ["ge@1", close, ["ticks", threshold]], ["lots", quantity], ["lots", 0]])
    same(capped, ["choose", ["ge@1", close, ["ticks", limit]], ["lots", replacement], target])
    x, y, spread, size, _ = DATA["cross"]
    delta, _ = DATA["alternative"]
    for name, ttl in WANT["ttl_ms"].items():
        same(plans[name]["decision"]["ttl_ms"], ttl)
    prior = plans["cross"]["decision"]["output"]
    bid = ["partial_bid", "buy", ["read", x + ".bid"], ["lots", size]]
    x_ask, y_ask = ["read", x + ".ask"], ["read", y + ".ask"]
    difference = [
        "subtractTicks@1",
        ["subtractTicks@1", x_ask, ["read", x + ".bid"]],
        ["subtractTicks@1", y_ask, ["read", y + ".bid"]],
    ]
    edge = plans["edge"]["decision"]
    assert edge["alignment"] == "same_time"
    signal = ["op", WANT["operations"]["edge"], difference]
    same(
        edge["output"],
        [
            "choose",
            ["ge@1", signal, ["ticks", 0]],
            ["bid", "buy", ["read", x + ".bid"], ["lots", 1]],
            ["empty"],
        ],
    )
    same(prior, ["choose", ["ge@1", difference, ["ticks", spread]], bid, ["unchanged"]])
    same(
        plans["revised"]["decision"]["output"],
        ["choose", ["ge@1", ["subtractTicks@1", x_ask, y_ask], ["ticks", delta]], bid, prior],
    )
    same(plans["swapped"], rebound(plans["revised"], dict(zip((x, y), DATA["roles"], strict=True))))
    same(plans["moved"], rebound(plans["confirmed"], {market: "Z"}))


def check_declarations(plans):
    assert plans.keys() == WANT["plans"].keys()
    rules = {name: value["decision"] for name, value in plans.items()}
    for name, (op, markets, states) in WANT["plans"].items():
        rule = rules[name]
        actual = [row[0] for row in rule.get("updates", [])]
        if "state" in rule:
            actual.append(rule["state"][0])
        assert (rule["op"], plans[name]["markets"], actual) == (op, markets, states), name
    check_outputs(plans)
    market, minimum, maximum, ceiling, size = DATA["quotes"]
    price = ["read", market + ".bid"]
    spread = ["subtractTicks@1", ["read", market + ".ask"], price]
    width = ["rangeTicks@1", ["read", market + ".minute"], DATA["clock_minutes"]]
    common = ["and@1", ["ge@1", spread, ["ticks", minimum]], ["le@1", width, ["ticks", maximum]]]
    added = ["add@1", ["read", market + ".inventory"], ["lots", size]]
    condition = ["and@1", common, ["le@1", added, ["lots", ceiling]]]
    bid = ["bid", "buy", price, ["lots", size]]
    same(rules["named"]["output"], ["choose", common, bid, ["empty"]])
    same(rules["window"]["output"], ["choose", condition, bid, ["empty"]])
    confirmed = ["and@1", ["previous", "previous"], condition]
    same(rules["confirmed"]["updates"], [["previous", False, condition]])
    output = ["choose", confirmed, bid, ["empty"]]
    same(rules["confirmed"]["output"], output)
    same(rules["armed"]["output"], ["choose", ["previous", "armed"], output, ["empty"]])
    same(
        rules["armed"]["updates"],
        [
            ["armed", False, confirmed],
            ["previous", False, ["and@1", condition, ["ge@1", spread, ["ticks", 3]]]],
        ],
    )
    state = WANT["state"]
    for name, update in (("prices", price), ("changed", ["add@1", price, ["ticks", 1]])):
        same(
            rules[name]["updates"],
            [["clip", state["clip"], ["lots", 2]], ["last", state["last"], update]],
        )
        last = ["previous", "last", "ticks"]
        same(
            rules[name]["output"],
            [
                "choose",
                ["ge@1", last, ["ticks", 1]],
                ["bid", "buy", last, ["previous", "clip", "lots"]],
                ["empty"],
            ],
        )
    for name in ("native", "observed"):
        same(rules[name]["inputs"], [condition, price])
        same(rules[name]["handler"], WANT["operations"][name])
        same(rules[name]["state"], ["previous", False])


def check_project(folder):
    project = folder / DATA["world"]
    same(
        dict(zip(("receipts", "jobs", "rows", "commands"), effects(project), strict=True)),
        WANT["effects"],
    )
    uri = (project / "gateway/state.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        assert db.execute("select name,version from operation_builds").fetchall() == [
            (DATA["register"], 1)
        ]


def check_first(report):
    original = json.loads((FIXTURES / (DATA["source"] + ".json")).read_bytes())
    first = {**original["expected"]["first"], **WANT["first"], "world": DATA["world"]}
    same({key: report[key] for key in first}, first)


def run_example(install, command, folder):
    start = perf_counter_ns()
    result = subprocess.run(
        [*command, folder],
        cwd=install.root,
        env=install.env,
        check=True,
        timeout=120,
        capture_output=True,
    )
    elapsed = perf_counter_ns() - start
    check_first(json.loads(result.stdout))
    check_project(folder)
    files = {p.stem: p.read_bytes() for p in folder.glob("*.json")}
    check_declarations({name: json.loads(blob) for name, blob in files.items()})
    before = {p: p.stat().st_mtime_ns for p in folder.glob("*.json")}
    repeated = subprocess.run(
        [*command, folder], cwd=install.root, env=install.env, timeout=30, capture_output=True
    )
    assert repeated.returncode != 0 and not repeated.stdout
    assert before == {p: p.stat().st_mtime_ns for p in folder.glob("*.json")}
    check_project(folder)
    return files, dict(
        existing_refused=True,
        elapsed_ns=elapsed,
        stdout_bytes=len(result.stdout),
        export_bytes=sum(map(len, files.values())),
    )


def authoring_guide_checks(install: Installed):
    root = install.root / "guide"
    root.mkdir()
    script = shutil.copy2(ROOT / "examples/python/authoring_guide.py", root)
    python, py = run_example(install, [install.tools / "python", "-I", script], root / "python")
    rust, rs = run_example(install, [install.tools / "qmtl-guide"], root / "rust")
    assert python == rust
    emit(
        stage="authoring_guide",
        python=py,
        rust=rs,
        plans=len(python),
        trade=False,
        **WANT["effects"],
    )
