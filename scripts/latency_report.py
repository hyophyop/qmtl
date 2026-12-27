"""Verify held measurement records and recompute every summary without running orders."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import defaultdict
import gzip
import json
from pathlib import Path

from .latency_inputs import LOAD
from .latency_io import digest, wire
from .latency_metrics import Outcome, arithmetic, distribution, handoff, population, resource


def unpack(root: Path, key: str, info: dict):
    if not key or any(c not in "abcdefghijklmnopqrstuvwxyzLI0123456789-_." for c in key):
        raise ValueError("bad case key")
    data = (root / f"{key}.json.gz").read_bytes()
    if digest(data) != info["sha256"]:
        raise ValueError(f"timing digest mismatch {key}")
    run = json.loads(gzip.decompress(data))
    if run["first_difference"] is not None or len(run["samples"]) != info["inputs"]:
        raise ValueError(f"input count {key}")
    consumers = tuple(row["consumer"] for row in run["samples"][0]["consumers"])
    commands = [dict(consumer=c, input=i, command=v) for i, v in run["expected"] for c in consumers]
    if len(commands) != info["commands"] or run["commands"] != commands:
        raise ValueError(f"missing command or unexpected write {key}")
    if run["cost"]["proof_digest"] != info["proof"]:
        raise ValueError("different log")
    if (
        sum(c["proof_bytes"] for s in run["samples"] for c in s["consumers"])
        != run["cost"]["log_bytes"]
    ):
        raise ValueError("incomplete log")
    if (
        sum(w["bytes"] for s in run["samples"] for c in s["consumers"] for w in c["writes"])
        != run["cost"]["command_bytes"]
    ):
        raise ValueError("incomplete send")
    return run


def classes(name, raw, ordinal):
    rows = raw["samples"]
    expected = dict(raw["expected"])
    quotes = set(raw["quotes"])
    indexes = sorted(quotes)
    blocked = {i for i, c, _ in raw["blocked"] if c == rows[0]["consumers"][ordinal]["consumer"]}
    phases = defaultdict(list)
    outcomes = []
    decisions = []
    dispatch = []
    replacements = []
    nondecisions = 0
    for i, s in enumerate(rows):
        c = s["consumers"][ordinal]
        receipt = s["receipt"]
        command = expected.get(i)
        is_timer = name in ("control", "b1") and (
            i % 3 == 1 if name == "control" else i == len(rows) - 1
        )
        # Timer's causal start is scheduled expiry, including wake-up lag.
        begin = s["schedule"] if is_timer else receipt
        idx = bisect_right(indexes, i)
        next_quote = rows[indexes[idx]]["receipt"] - begin if idx < len(indexes) else None
        wrote = c["writes"]
        if bool(command) != bool(wrote):
            raise ValueError(f"unaccounted command {i}")
        if command:
            end = wrote[-1]["last"]
            action = command[1]
            phases["first_byte"].append(wrote[0]["first"] - begin)
            phases["socket_or_record"].append(end - c["sync"])
        elif i in blocked:
            action = "reject"
            end = c["consume"]
        else:
            action = "none"
            end = c["decision"]
        if i not in quotes and not is_timer and not (name == "b1" and i == 1):
            nondecisions += 1
            continue
        outcome = Outcome(action, end - begin, next_quote, bool(command))
        outcomes.append(outcome)
        if command:
            dispatch.append(outcome)
        decisions.append(Outcome("none", c["decision"] - begin, next_quote, False))
        phases["worker_wait"].append(s["reading"] - receipt)
        phases["decode"].append(s["decode"] - s["reading"])
        phases["freeze_or_supply"].append(c["frozen"] - s["decode"])
        phases["decision"].append(c["decision"] - c["frozen"])
        if len(s["consumers"]) == 1:
            phases["reservation"].append(c["reservation"] - c["decision"])
            phases["consume"].append(c["consume"] - c["reservation"])
        phases["encoding"].append(c["encode"] - c["consume"])
        phases["log"].append(c["log"] - c["encode"])
        phases["sync"].append(c["sync"] - c["log"])
        phases["through_log"].append(c["end"] - begin)
        phases["from_schedule"].append(end - s["schedule"])
        phases["gc_overlap" if s["gc_inside"] else "outside_gc"].append(outcome.elapsed_ns)
        if name == "actions" and action == "cancel" and i + 2 in expected:
            # Independent later quote. Measure the interval without
            # counting this pair as a single mandated replacement.
            nxt = rows[i + 2]["consumers"][ordinal]
            if expected[i + 2][1] != "new" or i + 1 in expected:
                raise ValueError("not a cancel/final/reopen sequence")
            replacements.append(Outcome("replace", nxt["writes"][-1]["last"] - begin, next_quote, True))
    by_action = {k: population([o for o in outcomes if o.action == k]) for k in LOAD["internal_us"]}
    return {
        "cancel_to_next_open": population(replacements),
        "actions": by_action,
        "all": population(outcomes),
        "send": population(dispatch),
        "decide": population(decisions),
        "not_decisions": nondecisions,
        "stages": {k: distribution(v) for k, v in phases.items()},
        "first_ns": outcomes[0].elapsed_ns if outcomes else None,
        "steady": population(outcomes[1:]),
    }


def report(root: Path):
    meta = json.loads((root / "manifest.json").read_bytes())
    if meta["load"] != LOAD:
        raise ValueError("wrong load contract")
    review = meta.get("groups") == ["review"]
    if review:
        from .market_cases import expected_trials, verify_trial

        review_cases = expected_trials(meta)
    groups = defaultdict(set)
    results = {}
    for key, info in meta["cases"].items():
        raw = unpack(root, key, info)
        if review:
            verify_trial(key, review_cases[key], info, raw)
        data = raw["samples"]
        roles = {
            c["consumer"]: classes(info["name"], raw, n) for n, c in enumerate(data[0]["consumers"])
        }
        metrics = handoff(data, info["name"] in ("burst", "review-burst", "review-delayed"))
        ok = metrics["over"] == 0 and metrics["recovered"] is not False
        for s in roles.values():
            ok = (
                ok
                and not s["all"]["missed"]
                and not s["decide"]["missed"]
                and not s["actions"]["replace"]["missed"]
            )
        if roles:
            groups[(info["name"], info["inputs"], len(roles))].add(info["proof"])
        results[key] = dict(
            resource=resource(raw),
            queue=metrics,
            by_role=roles,
            internal_deadlines=ok if roles and raw["definition"] in ("B1", "M") else None,
            quotes=len(raw["quotes"]),
        )
    for name, proofs in groups.items():
        if len(proofs) != 1:
            raise ValueError(f"non-equivalent outcomes for {name}: {len(proofs)} proofs")
    return {
        "manifest_sha256": digest((root / "manifest.json").read_bytes()),
        "cases": results,
        "tail": arithmetic(),
    }


def compact(result):
    for key, row in result["cases"].items():
        for who, role in row["by_role"].items():
            sizes = role["all"]
            sends = role["send"]
            yield [
                key,
                who,
                *[sizes[k] for k in ("n", "p50", "p95", "p99", "p999", "max", "missed")],
                sends["n"],
                sends["missed"],
                row["queue"]["over"],
                row["queue"]["max_waiting"],
                row["queue"]["burst_recovery_ns"],
                row["internal_deadlines"],
            ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    data = report(args.root)
    if args.summary:
        args.summary.write_bytes(wire(data) + b"\n")
    print(
        "run role n p50_ns p95_ns p99_ns p999_ns max_ns missed sent late queue_over max_waiting recovery_ns internal"
    )
    for row in compact(data):
        print(*row)


if __name__ == "__main__":
    main()
