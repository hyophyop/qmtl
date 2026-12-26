"""Extract reproducible D1 observations from two completed, trusted trial logs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .mode_checks import EXPECTED, INPUT
from .sdk_conformance import SAMPLE

STAGES = {
    "positions",
    "matrix",
    "dedicated",
    "two_submissions",
    "continuous",
    "continuous_storage",
    "external_errors",
    "recovery",
    "equivalence",
    "remote",
    "environment",
    "guest_passed",
    "passed",
}


def observations(path: Path):
    for line in path.read_text().splitlines():
        if line.startswith("{") and '"stage":' in line:
            value = json.loads(line)
            if value["stage"] in STAGES:
                yield value


def validate(report):
    local = report["installed"]
    guest = report["guest"]
    assert local[-1] == {"stage": "passed"} and guest[-1] == {"stage": "guest_passed"}

    def only(rows, stage):
        return [row for row in rows if row["stage"] == stage]

    pairs = {(s, m) for s in INPUT["sdk"] for m in INPUT["modes"]}
    assert len(pairs) == EXPECTED["pairs"]
    for stage in ("positions", "matrix", "continuous_storage", "continuous"):
        attempts = only(local, stage)
        assert len(attempts) == len(pairs)
        assert {(row["sdk"], row["mode"]) for row in attempts} == pairs
    assert len(only(local, "recovery")) == len(pairs) + len(INPUT["sdk"])
    assert {(row["sdk"], row["mode"]) for row in only(local, "recovery")} == pairs
    assert {r["sdk"] for r in only(local, "external_errors")} == set(INPUT["sdk"])
    assert {r["sdk"] for r in only(guest, "recovery")} == set(INPUT["sdk"])
    assert len({r["artifact"] for r in only(local, "positions")}) == 1
    assert {r["sdk"] for r in only(local, "dedicated")} == set(INPUT["sdk"])
    assert {r["sdk"] for r in only(guest, "remote")} == set(INPUT["sdk"])
    for r in only(guest, "remote"):
        assert r["verified_tls"] and r["applied"] == 20 and r["retained"] == 5
    for r in only(local, "matrix") + only(local, "dedicated"):
        assert r["ownership"] == EXPECTED["actions"] and not r.get("skipped")
        assert r["ack_recovery_ms"] > 0 and r["reopen_ms"] > 0
    for r in only(local, "continuous_storage"):
        assert (r["boundary"], r["late"], r["stored_after"]) == (6, 20, 20)
    for r in only(local, "positions") + only(local, "dedicated"):
        assert [row[:2] for row in r["relative"]] == [q[:2] for q in SAMPLE["input"]["quotes"]]
        for row in r["relative"]:
            point = dict(zip(r["columns"], row, strict=True))
            assert all(point[a] <= point[b] for a, b in EXPECTED["causal_edges"])
    for r in only(local, "recovery") + only(guest, "recovery"):
        assert r["gap"] == 14 and r["after"] == 20 and r["transport_loss"] and r["subscriptions"] == 1


def main():
    if not __debug__:
        raise RuntimeError("Contract assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installed", type=Path)
    parser.add_argument("guest", type=Path)
    args = parser.parse_args()
    report = {key: list(observations(value)) for key, value in vars(args).items()}
    validate(report)
    print("{")
    for section, rows in report.items():
        print("  " + json.dumps(section) + ": [")
        print(",\n".join("    " + json.dumps(x, sort_keys=True) for x in rows))
        print("  ]" + ("," if section == "installed" else ""))
    print("}")


if __name__ == "__main__":
    main()
