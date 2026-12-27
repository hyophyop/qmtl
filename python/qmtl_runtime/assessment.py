"""Reproducible campaign evidence. Effects are confined to the kernel and clock."""

from __future__ import annotations

import time
from collections import Counter
from contextlib import nullcontext

from .config import Settings
from .kernel import Kernel
from .operation_journal import checked_recording
from .qualification import qualification
from .recording import Campaign, fingerprint, graph
from .transport import Failure

# Stable units of the finite recording contract.
MAX_LOTS = 12
CASH = 100_000
PRICE_SCALE = 100
FEE = 10


def assess_input(body: Campaign) -> dict:
    return {
        "strategy": body.trial.strategy,
        "recording": body.trial.recording,
        "backfill": body.backfill,
    }


def observed(rows: list[dict]) -> dict:
    quotes = [r["event"] for r in rows if r["event"]["type"] == "quote"]
    times = [q["at"][1] for q in quotes]
    arrivals = {}
    for q in quotes:
        arrivals.setdefault(q["market"], []).append(q["seq"])
    return {
        "quotes": len(quotes),
        "by_market": [[m, seq[0], seq[-1], len(seq)] for m, seq in arrivals.items()],
        "positions": [quotes[0]["seq"], quotes[-1]["seq"]] if quotes else [],
        "burst": max(Counter(times).values(), default=0),
        "min_spacing_ms": min(
            (second - first for first, second in zip(times, times[1:])), default=None
        ),
        "max_application_delay_ms": max((q["at"][2] - q["at"][1] for q in quotes), default=None),
        "automatic": sum(r["automatic"] for r in rows),
    }


def scope_hold(body: Campaign, build: str, report: dict, support: dict) -> str | None:
    trial = body.trial
    load = body.load
    if trial.artifact not in ("current", build):
        return "artifact_mismatch"
    if report["outcome"] != "candidate":
        return report["outcome"]
    if body.execution == "replay":
        return "replay_only"
    if (
        trial.strategy["markets"][0] != load["market"]
        or load["market"] != "X"
        or load["sharing"] != "account"
        or load["rules"] != 1
        or load["feed"] != "recorded"
    ):
        return "unqualified"
    if trial.recording["config"]["inventory"] != 1 or report["simulation"]["peak"] > MAX_LOTS:
        return "outside_approval"
    if any(p[2] <= 0 for p in report["simulation"]["postings"] if p[1] == "mark"):
        return "invalid_price"
    return support["finding"]


def decision_simulation(simulation: dict) -> dict:
    rows = simulation["rows"]
    actions = [row["command"] for row in rows if row["command"]]
    fills = [r for r in rows if r["event"]["type"] == "fill" and r["intent"] != "duplicate"]
    return {
        "orders": actions,
        "inventory": simulation["inventory"],
        "new_fills": len(fills),
        **({"preparation": simulation["preparation"]} if "preparation" in simulation else {}),
        **{key: simulation[key] for key in ("quotes", "fill_judgments", "applied", "first")},
    }


def certificate(
    settings: Settings,
    subject: str,
    run: str,
    version: int,
    body: Campaign,
    report: dict,
    history: dict,
    timing: dict,
) -> dict:
    plan = body.plan()
    simulation = report.get("simulation")
    rows = simulation["rows"] if simulation else []
    actual = observed(rows)
    support = qualification(plan, settings.artifact, settings.mode, actual)
    why = scope_hold(body, settings.artifact, report, support)
    stamp = {
        "project": settings.project,
        "run": run,
        "world": "paper",
        "author": subject,
        "slot": body.slot,
        "account": body.account,
        "graph": graph(plan),
        "input": fingerprint([plan["input"], plan["backfill"]]),
        "artifact": settings.artifact,
        "policy": body.policy,
        "placement": plan["placement"],
        "load": plan["load"],
        "execution": plan["execution"],
        "assessment": fingerprint([report, support, why]),
        "revision": version,
    }
    return {
        "binding": stamp,
        "proof": fingerprint(stamp),
        "plan": plan,
        "history": history,
        "finding": why,
        "report": report,
        "support": support,
        "timing": timing,
        "simulation": decision_simulation(simulation) if simulation else None,
        "limit": MAX_LOTS,
        "opening": body.trial.recording["config"].get("inventory", 0)
        if isinstance(body.trial.recording["config"], dict)
        else 0,
    }


def evaluate(
    settings: Settings,
    local: Kernel,
    subject: str,
    run: str,
    version: int,
    body: Campaign,
    accepted_ns: int,
    warm: bool,
) -> dict:
    data = assess_input(body)
    timing = {
        "accepted_ns": accepted_ns,
        "started_ns": time.time_ns(),
        "reused_kernel": warm,
        "data_ready_ns": None,
        "executable_ns": None,
        "first_judgment_ns": None,
    }
    history = {
        "original": len(body.trial.recording["history"]),
        "provided": len(body.backfill),
        "missing": [],
        "supplemented": [],
        "versions": [],
    }
    worker = body.trial.placement == "worker"
    try:
        with Kernel(settings.kernel) if worker else nullcontext(local) as kernel:
            prepared = kernel("campaignPrepare", **data)
            history.update(
                missing=prepared["missing"],
                supplemented=prepared["supplemented"],
                versions=prepared["history"],
                cut=prepared["cut"],
            )
            if not prepared["missing"]:
                timing["data_ready_ns"] = time.time_ns()
                # Exercise a real prefix. A first result is timed only when it
                # contains a valid quote judgment and matches the full report.
                prefix = body.trial.recording
                prefix = {**prefix, "history": prefix["history"] + body.backfill}
                timing["executable_ns"] = time.time_ns()
                first = None
                for n, event in enumerate(prefix["events"], 1):
                    if event["type"] != "quote":
                        continue
                    attempt = kernel(
                        "strategyReplay",
                        strategy=body.trial.strategy,
                        evaluation="incremental",
                        recording={**prefix, "events": prefix["events"][:n]},
                    )
                    last = attempt["rows"][-1] if attempt["rows"] else None
                    if (
                        last
                        and last["judged"]
                        and last["intent"] != "unavailable"
                        and "blocked" not in last
                    ):
                        first = attempt["rows"]
                        timing["first_judgment_ns"] = time.time_ns()
                        break
                report = kernel("campaignAssess", **data)
                sim = report.get("simulation")
                if first and sim and sim["rows"][: len(first)] != first:
                    raise Failure("different_result", stage="prefix")
                if sim:
                    sim["rows"] = checked_recording(body.plan(), run, sim["rows"])
            else:
                report = {"outcome": "missing_history", "first_difference": None, "simulation": None}
    except Failure as exc:
        if exc.code in ("kernel_unavailable", "connection_failed", "outcome_unknown"):
            raise
        report = {"outcome": exc.code, "first_difference": None, "simulation": None}
    timing["assessed_ns"] = time.time_ns()
    return certificate(settings, subject, run, version, body, report, history, timing)
