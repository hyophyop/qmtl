"""Recompute latency, backlog, account reserves and interruption outcomes offline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from . import action_report, budget_trial, confirmation_checks, latency_report
from .action_cases import DATA as ACTIONS
from .campaign_trial import checksum
from .dispatch_cases import case, wait_cases
from .latency_io import wire
from .placement_trial import usage
from .sdk_conformance import ROOT

VOLUMES = {
    "first": ("synthetic", "market-placement"),
    "reverse": ("reverse",),
    "operation": ("operation",),
}


def read(path):
    return json.loads(path.read_bytes())


def same_build(version, record):
    assert record["revision"] == version["commit"]
    assert record["kernel"] == version["sha256"]["qmtl-kernel"]
    assert record["ghc"] == version["ghc"] and record["cabal"] == version["cabal"]


def interrupt(data):
    seed, want = case("dispatch_recovery")
    stops = seed["interruptions"]
    assert [row["interruption"] for row in data["process"]] == stops
    for i, row in enumerate(data["process"]):
        decision = {**row["restored"], "resends": row["resends"]}
        assert {k: decision[k] for k in want["after_loss"]} == want["after_loss"]
        size = len(wire(row["consumption"]))
        assert row["full"] == size and row["bytes"] == (0, size // 2, size)[i]
        assert len(row["elapsed_ns"]) == 3 and row["elapsed_ns"] == sorted(row["elapsed_ns"])
        assert row["consumption"]["consumed"]
        assert row["consumption"]["order"] == decision["pending"][0]
    seen = data["waiting"]
    expected = {name: reason for name, *_, reason in wait_cases()}
    assert {name: row["reason"] for name, row in seen.items()} == expected
    assert [seen[name]["consumed"] for name in expected] == want["consumed"]
    for row in seen.values():
        assert row["reserved"] == seed["size"]
        assert bool(row["bytes"]) == bool(row["consumed"])
    return dict(held=sum(not r["consumed"] for r in seen.values()), interruptions=len(stops), resends=0)


def load(root, version, group):
    meta = read(root / "manifest.json")
    same_build(version, meta)
    assert meta["reverse"] == (group == "reverse")
    assert len(meta["load_average"]) == 3
    previous = {}
    for segment in VOLUMES[group]:
        historical = read(ROOT / "verification/m5-latency" / segment / "manifest.json")
        previous.update(historical["cases"])
    for sdk, name in [("python", "strategies.py"), ("rust", "qmtl-strategies")]:
        assert meta["sdk"][sdk]["program"] == version["sha256"][name]
        assert meta["sdk"][sdk]["digest"] == historical["sdk"][sdk]["digest"]
    assert meta["cases"].keys() == previous.keys()
    all_rows = latency_report.report(root)
    results = all_rows["cases"]
    trials = {}
    for key, info in meta["cases"].items():
        # Judge behavior and required input counts independently of timings or binary changes.
        for field in ("inputs", "commands", "arrival_ns", "proof", "options", "sdk", "socket"):
            if info[field] != previous[key][field]:
                raise ValueError(f"{group}/{key}/{field} differs from the recorded M5 baseline")
        outcome = results[key]
        queue = outcome["queue"]
        assert sum(row[0] for row in queue["intervals"]) == info["inputs"]
        assert all(sum(row[i] for row in queue["intervals"]) == info["inputs"] for i in (1, 2, 3))
        sent = 0
        roles = {}
        for role, row in outcome["by_role"].items():
            all_actions = row["all"]
            sends = row["send"]
            assert sends["n"] == sends["denominator"] and not sends["unissued"] and not sends["pending"]
            sent += sends["n"]
            roles[role] = dict(
                samples=all_actions["n"],
                p99_ns=all_actions["p99"],
                p999_ns=all_actions["p999"],
                max_ns=all_actions["max"],
                missed=all_actions["missed"],
                sent=sends["n"],
                send_missed=sends["missed"],
                decision_missed=row["decide"]["missed"],
            )
        assert sent == info["commands"]
        trials[key] = dict(
            inputs=info["inputs"],
            quotes=outcome["quotes"],
            internal=outcome["internal_deadlines"],
            commands=sent,
            roles=roles,
            **{
                k: queue[k]
                for k in (
                    "max_waiting",
                    "max_pending",
                    "max_since_schedule",
                    "over",
                    "recovered",
                    "burst_recovery_ns",
                    "drain_after_last_ns",
                )
            },
        )
    if group != "operation":
        plans = read(root / "placement.json")
        assert plans["kernel"] == meta["kernel"] and len(plans["policies"]) == 36
        assert set(plans["usage"]) == {"LL", "LI", "IL", "II", "one"}
        for name, record in plans["usage"].items():
            key = f"placement-{name}"
            raw = latency_report.unpack(root, key, meta["cases"][key])
            assert usage(raw, meta, name) == record
        for policy in plans["policies"]:
            chosen = policy["selected"].get("layout")
            if chosen:
                start = meta["future"][0]

                def cost(name):
                    return sum(
                        t["cost"] for t in plans["usage"][name]["windows"][start : start + policy["h"]]
                    )

                assert (
                    policy["paired_net_ns"]
                    == cost("LL") - cost(chosen) - policy["extra_setup_ns"] - policy["search_ns"]
                )
            else:
                assert policy["paired_net_ns"] is None
    return trials


def accounts(root, version):
    output = {}
    for file in ("actions.json.gz", "paired.json.gz"):
        meta = action_report.read(root / file)
        same_build(version, meta)
        assert meta["artifact"] == version["artifact"]
        if file == "paired.json.gz":
            assert meta["comparison_cycles"] == ACTIONS["comparison_cycles"]
            groups = action_report.comparison(meta)
        else:
            assert meta["runs"] == ACTIONS["runs_per_cell"]
            groups = {"full": action_report.report(meta)}
        output[file] = {
            mode: {
                sink: {
                    name: {k: row[k] for k in ("n", "missed", "p50", "p99", "max")}
                    for name, row in summary["populations"].items()
                }
                for sink, summary in sinks.items()
            }
            for mode, sinks in groups.items()
        }
    return output


def summarize(root):
    basis = read(root / "basis.json")
    version = basis["version"]
    assert not version["modified"] and basis["market"] == read(ROOT / "verification/m7-market.json")
    trials = {part: load(root / part, version, part) for part in VOLUMES}
    for key, n in basis["market"]["rows"].items():
        assert trials["first"]["market-" + key]["quotes"] == n
    results = accounts(root, version)
    budget = root / "capacity/raw.json.gz"
    raw = action_report.read(budget)
    same_build(version, raw)
    assert raw["runs"] == budget_trial.DATA["runs"]
    assert read(root / "capacity/observed.json") == dict(
        sha256=checksum(budget), results=budget_trial.verify(raw)
    )
    replay = interrupt(read(root / "process.json"))
    confirmations = read(root / "confirmed.json")
    confirmation_checks.verify_recording(confirmations, version["artifact"])
    hashes = {
        str(p.relative_to(root)): checksum(p)
        for p in root.rglob("*")
        if p.is_file() and p != root / "observed.json" and p.name != ".DS_Store"
    }
    return dict(
        version=version,
        sha256=hashes,
        cases=trials,
        actions=results,
        dispatch=replay,
        confirmations=confirmations["trials"],
        deadline="exploratory",
        live=False,
    )


def verify(root, *, seal=False):
    result = summarize(root)
    path = root / "observed.json"
    if seal:
        with path.open("x") as out:
            json.dump(result, out, indent=2, sort_keys=True)
            out.write("\n")
    assert result == read(path)
    print(
        json.dumps(
            dict(
                stage="load_verified",
                cases=sum(map(len, result["cases"].values())),
                build=result["version"]["artifact"],
                **result["dispatch"],
            )
        )
    )
    return result


def main():
    if not __debug__:
        raise RuntimeError("Verification requires enabled assertions")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--seal", action="store_true")
    args = p.parse_args()
    verify(args.directory.resolve(), seal=args.seal)


if __name__ == "__main__":
    main()
