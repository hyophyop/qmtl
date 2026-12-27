"""Independent arithmetic for SDK-COMPOSITION. No SDK, kernel or service imports."""
import json
from pathlib import Path

ROOT = Path("contracts/fixtures")
CASE = json.loads((ROOT / "composition.json").read_text())
AUTHOR = json.loads((ROOT / "strategy_authoring.json").read_text())
DATA = CASE["input"]
WANT = CASE["expected"]


def test_slot_references_and_units():
    program = DATA["strategy"]
    assert WANT["feature"] == f"strategy@{program['ir']}"
    assert program["markets"] == ["X"] and program["triggers"] == ["quote"]
    ports = {name: (source, unit) for name, source, unit in program["ports"]}
    assert len(ports) == len(program["ports"]) == 4
    d = program["decision"]
    choose, guard, yes, no = d["output"]
    assert choose == "choose" and yes[1] == d["slot"] == "buy"
    assert yes[2:] == [["read", "X.bid"], ["lots", 1]] and no == ["empty"]
    assert ports[yes[2][1]] == ("quote.bid", "ticks")
    spread, width = guard[1][1:]
    assert [ports[arg[1]] for arg in spread[1][1:]] == [
        ("quote.ask", "ticks"),
        ("quote.bid", "ticks"),
    ]
    assert ports[width[1][1][1]] == ("closed.minute", "bars")
    assert ports[guard[2][1][1][1]] == ("self.inventory", "lots")
    b = AUTHOR["input"]["base"]
    assert (spread[2], width[2], guard[2][2]) == (
        ["ticks", b["minimum_ticks"]],
        ["ticks", b["maximum_ticks"]],
        ["lots", b["ceiling_lots"]],
    )


def test_exact_closed_minutes_and_one_gap():
    h = AUTHOR["input"]["history"]
    highs = {h["last_end_ms"] - i * h["period_ms"]: h["high_ticks"] for i in range(h["count"])}
    end, high = h["older_high"]
    highs[end] = high
    windows = [sorted(highs, reverse=True)[:size] for size in DATA["windows"]]
    assert [max(highs[t] for t in w) - h["low_ticks"] for w in windows] == WANT["widths"]
    gap = DATA["selection"]["gap"]
    assert ["unavailable" if gap in w else "ready" for w in windows] == WANT["coverage"]
    selected = DATA["selection"]
    assert [5 if ask >= 9 else "unavailable" for _, ask in selected["quotes"]] == WANT["selected_gap"]
    assert WANT["strict_gap"] == ["unavailable"] * len(selected["quotes"])


def test_duplicate_receipt_does_not_advance_state():
    previous = False
    seen = {}
    rows, versions = [], []
    for _, seq, _, bid, ask in DATA["state_cases"]:
        if seq in seen:
            assert seen[seq] == (bid, ask)
            label = "duplicate"
        else:
            seen[seq] = (bid, ask)
            eligible = ask - bid >= 5
            label = "bid" if previous and eligible else "empty"
            previous = eligible
        rows.append([label, previous])
        versions.append(len(seen))
    assert rows == WANT["confirmed"]
    assert versions == WANT["versions"]
    assert [x[0] for x in rows] == AUTHOR["expected"]["confirmed_results"]
    assert [x[1] for x in rows] == AUTHOR["expected"]["previous_after"]


def test_first_refusal_sites_extend_the_shared_contract():
    assert WANT["invalid_at"][:6] == AUTHOR["expected"]["invalid"][:6]
    assert len(DATA["invalid_at"]) == len(WANT["invalid_at"]) == 12
    assert [row[1][1][2] for row in DATA["invalid_at"][6:8]] == [0, 513]
    assert [row[1] for row in WANT["invalid_at"][-2:]] == ["sell", "choose.no"]


def test_an_idle_clock_expires_only_the_current_quote():
    ttl = AUTHOR["input"]["variants"]["timer"]["ttl_ms"]
    clock = DATA["clock"]
    assert clock == {"type": "advance", "at": [ttl, ttl, ttl]}
    assert DATA["limits"] == {"depth": 32, "nodes": 8192, "updates": 32}
    for index, events in enumerate(DATA["ties"]):
        expiry = None
        version = 0
        judgments, versions = [], []
        for i, event in enumerate(events):
            now = ttl if i else 0
            if event == "quote":
                judgments.append("bid" if version else "empty")
                version += 1
                expiry = now + ttl
            elif expiry == now:
                judgments.append("withdraw")
                expiry = None
            else:
                judgments.append("no_trigger")
            versions.append(version)
        assert judgments == WANT["ties"][index]
        assert versions == WANT["tie_versions"][index]
