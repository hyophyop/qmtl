"""Apply the independent observation and authority vectors at a WorldService cut."""

import json
from pathlib import Path


def fixture(name):
    return json.loads(
        (Path(__file__).resolve().parents[1] / "contracts" / "fixtures" / f"{name}.json").read_bytes()
    )


def decisions():
    source = fixture("authority")
    data, evidence = source["input"], source["expected"]
    for rule, key, samples in [("D4", "promotion", "requests"), ("D5", "revocation", "cases")]:
        group = data[key]
        common = {k: v for k, v in group.items() if k not in (samples, "separate_approver")}
        if rule == "D5":
            common["skew"] = 0
        for case, status, reason in zip(
            group[samples], evidence[key + "_gate"], evidence[key + "_reason"], strict=True
        ):
            yield rule, {**common, **case}, dict(decision=status, reason=reason)


def bars():
    data = fixture("d3_boundaries")
    yield from zip(data["input"]["cases"], data["expected"]["selection_or_reason"], strict=True)


def exercise(check):
    # This function cannot approve or advance any campaign.
    counts = dict(D3=0, D4=0, D5=0)

    def call(rule, case):
        result = check("policy_check", rule=rule, sample=case)
        assert set(result) == {"finding", "trading", "authority", "rule"}
        assert result["trading"] is result["authority"] is False
        assert result["rule"] == rule
        counts[rule] += 1
        return result["finding"]

    for case, expected in bars():
        result = call("D3", case)
        assert result["outcome"] == expected, (case, result)
        assert all(t <= case[0] for t in result["visible"])
    fixture_set = fixture("bar_selection")
    source, expected = fixture_set["input"], fixture_set["expected"]
    closes = {row["id"]: row["close_ms"] for row in source["bars"]}
    for key, age in [("default", None), ("explicit_fallback", source["fallback_max_age_ms"])]:
        for cut, wanted in zip(source["cuts"], expected[key], strict=True):
            rows = [
                [b["close_ms"], b["received_ms"], b["id"] in cut["applied"], b["id"] in cut["final"]]
                for b in source["bars"]
            ]
            case = [cut["at_ms"], list(closes.values()), age, rows]
            outcome = call("D3", case)["outcome"]
            assert (outcome if type(outcome) is int else None) == closes.get(wanted), (case, outcome)
    for rule, case, expected in decisions():
        assert call(rule, case) == expected, case
    return counts
