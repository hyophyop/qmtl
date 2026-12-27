"""Check the registered candidate matrix, common outcomes and leave-one-out costs."""

from __future__ import annotations

import json

from qmtl_runtime.market_history import BATCH
from qmtl_runtime.path_cost import Evaluation, Evidence, Window, choose_plan
from qmtl_runtime.path_policy import Observed

from .latency_metrics import distribution
from .market_report import LIMIT, compare, costs, observations, require
from .network_baseline import BUDGET, POINTS, timeline
from .network_probe import ADOPTION, CHOICES
from .network_report import assess, report, totals

PLAN = json.loads(ADOPTION.read_bytes())
BOUNDS = PLAN["limits"]
CONTROL = {"ready": "ready-observe", "workers": "workers-observe"}
LEAVE_OUT = {
    "ready-workers": ("ready", "workers"),
    "direct-workers": ("direct", "workers"),
    "direct-ready": ("direct", "ready"),
    "all": ("direct-ready", "direct-workers", "ready-workers"),
}


def verify_run(sample):
    row = sample["row"]
    duration = (row["finished"] - row["base"]) * 1000
    require(all(type(sample[k]) is int for k in ("setup_ns", "close_ns")), "clock units")
    require(
        sample["whole_ns"] == sample["setup_ns"] + duration + sample["close_ns"]
        and min(sample["setup_ns"], sample["close_ns"]) >= 0,
        "partial lifecycle",
    )
    method = CHOICES[sample["method"]]
    queue = sample["ready"]
    if method.ready == "off":
        require(queue is None, "inactive writer")
        return
    sizes = queue["sizes"]
    allowed = {str(i) for i in range(1, BOUNDS["max_commit_group"] + 1)}
    require(
        all(k in allowed and type(n) is int and n > 0 for k, n in sizes.items()),
        "unbounded cohort",
    )
    require(
        all(type(queue[key]) is int for key in ("commits", "peak"))
        and sum(sizes.values()) == queue["commits"] > 0
        and queue["peak"] >= 0,
        "commit count",
    )
    # Each interruption commits alone. A selection and its application are
    # separate tickets, even if several consumers shared the final commit.
    possible_min = 0
    entries = 0
    for lane in row["lanes"].values():
        count = len(lane["rows"])
        interruptions = lane["entries"] - 2 * count
        possible_min += 2 * ((count + BATCH - 1) // BATCH) + interruptions
        entries += lane["entries"]
    tickets = (
        sum(int(k) * n for k, n in sizes.items()) if method.ready == "apply" else queue["commits"]
    )
    require(possible_min <= tickets <= entries, "unmatched writes")


def outcomes(samples):
    rows = [s["row"] for s in samples]
    for sample in samples:
        verify_run(sample)
    stats = costs(rows)
    body = totals(samples, stats=stats)
    queue = [s["ready"] for s in samples if s["ready"] is not None]
    by_reader = {}
    for name in ("A", "B")[: rows[0]["arm"]["readers"]]:
        times = [obs[-1] for r in rows for obs in observations(r, name).values()]
        by_reader[name] = dict(late=sum(t > LIMIT for t in times), record_us=distribution(times))
    require(sum(r["late"] for r in by_reader.values()) == body["late"], "mismatched misses")
    return dict(
        scheduled=body["scheduled"],
        unavailable=body["unavailable"],
        required=body["required"],
        decisions_late=body["late_decision"],
        records_late=body["late"],
        by_reader=by_reader,
        by_market=stats["by_market"],
        stage_us={k: v for k, v in stats["us"].items() if k.startswith("step_")},
        commands=body["control"]["required"],
        commands_late=body["control"]["late"],
        commands_unavailable=body["control"]["unavailable"],
        control_record_us=body["control"]["record_us"],
        first=body["first"],
        omitted=body["omitted"],
        repeated=body["repeated"],
        expired=body["expired"],
        issued=body["control"]["emitted"],
        cpu_ns=[s["owner_cpu_ns"] + s["children_cpu_ns"] for s in samples],
        whole_ns=body["whole_ns"],
        setup_ns=sum(s["setup_ns"] for s in samples),
        close_ns=sum(s["close_ns"] for s in samples),
        peak_bytes=body["peak_bytes"],
        bytes=dict(
            input=body["application_bytes"],
            journal_body=body["journal_body_bytes"],
            decisions=body["decision_bytes"],
            commands=body["control"]["bytes"],
        ),
        copies=body["frames"],
        requests=0,  # Isolated file replay. No sockets are opened to an exchange.
        queue_peak=body["queue_peak"],
        end=body["queue_end"],
        waits=body["capacity_misses"],
        recovery=body["recovery_misses"],
        drain_p99=body["drain_us"]["p99"],
        recovered_us=max(
            (t for v in stats["by_market"].values() for t in v["burst_recovery_us"]), default=None
        ),
        misses=body["omitted"] + body["repeated"] + body["expired"],
        ready_peak=max((q["peak"] for q in queue), default=0),
        commits=sum(q["commits"] for q in queue) if queue else None,
        owners=2 if CHOICES[samples[0]["method"]].workers == "apply" else 1,
        us={
            name: [d["p50"], d["p99"]]
            for name, d in dict(**body["us"], write=body["control"]["record_us"]).items()
        },
    )


def limits(stats):
    return {
        "controls": (stats["commands_late"], BOUNDS["misses_per_control"]),
        **{
            name: (r["late"], BOUNDS["misses_per_reader"]) for name, r in stats["by_reader"].items()
        },
        "decisions": (stats["decisions_late"], 0),
        "queue": (stats["waits"], BOUNDS["misses_queue"]),
        "recovery": (stats["recovery"], BOUNDS["misses_recovery"]),
        "owners": (stats["owners"], BOUNDS["max_workers"]),
        "requests": (stats["requests"], BOUNDS["additional_network_requests"]),
        "waiters": (stats["ready_peak"], BOUNDS["max_ready_waiters"]),
        "rss": (stats["peak_bytes"], BOUNDS["max_process_rss_bytes"]),
        "cpu": (max(stats["cpu_ns"]), BOUNDS["max_cpu_ns_per_trial"]),
    }


def evaluate(key, off, observed, active, at):
    """Offline verdict at the end of this capture. It grants no continuing authority."""
    spec = limits(active)
    policy = Evaluation(
        key, tuple((k, limit) for k, (_, limit) in spec.items()), BOUNDS["repeats"], 1, 0, 0, 0
    )

    def evidence(s):
        return Evidence(
            key,
            Observed(1, 1, at, 1),
            not (s["misses"] or s["end"]),
            s["commands"] == s["issued"],
            tuple((k, v) for k, (v, _) in limits(s).items()),
        )

    windows = tuple(
        Window(*w)
        for w in zip(off["cpu_ns"], (observed or off)["cpu_ns"], active["cpu_ns"], strict=True)
    )
    verdict = choose_plan(
        policy,
        windows,
        baseline=evidence(off),
        candidate=evidence(active),
        applied=False,
        age=0,
        now_us=at,
        plan=1,
        generation=1,
    )
    return dict(
        decision=verdict.action.value,
        reason=verdict.reason,
        gain=verdict.gain,
        failed=[k for k, (v, limit) in spec.items() if v > limit],
        observation_cpu_ns=[w.overhead for w in windows] if observed else None,
        savings_cpu_ns=[w.savings for w in windows],
        apply_minus_observe_cpu_ns=[w.apply - w.observe for w in windows] if observed else None,
    )


def command_regression(before, after):
    first_later = first_new_miss = None
    for a, b in zip(before, after, strict=True):
        for x, y in zip(timeline(a), timeline(b), strict=True):
            require((x.index, x.repeat) == (y.index, y.repeat), "unmatched commands")
            if x.elapsed[-1] >= y.elapsed[-1]:
                continue
            witness = dict(
                repeat=x.repeat,
                index=x.index,
                first_later=next(
                    k for k, u, v in zip(POINTS, x.elapsed, y.elapsed, strict=True) if v > u
                ),
                reference_us=list(x.elapsed),
                candidate_us=list(y.elapsed),
            )
            if first_later is None:
                first_later = witness
            if first_new_miss is None and x.elapsed[-1] <= BUDGET < y.elapsed[-1]:
                first_new_miss = witness
    return dict(command_first_later=first_later, command_first_new_late=first_new_miss)


def changes(baseline, other, reader):
    def rows(samples):
        return [item["row"] for item in samples]

    before, after = rows(baseline), rows(other)
    results = compare(before, after, user=reader)
    gains = results["record_gain_us"]
    require(
        gains["n"]
        == sum(len(observations(r, reader)) for r in before)
        == sum(len(observations(r, reader)) for r in after),
        "incomplete pairing",
    )
    if reader == "B":
        del results["command_gain_us"], results["command_earlier"]
    else:
        require(
            results["command_gain_us"]["n"] == sum(len(r["recording"]["rows"]) for r in before),
            "incomplete command pairs",
        )
        results.update(command_regression(before, after))
    return results


def cohort(key, group):
    require(set(group) == set(PLAN["options"]), "missing configuration")
    require(all(len(samples) == BOUNDS["repeats"] for samples in group.values()), "missing window")
    at = max(s["row"]["finished"] for samples in group.values() for s in samples)
    table = {name: outcomes(samples) for name, samples in group.items()}
    off = table["off"]
    scores = {}
    for name, metric in table.items():
        if name == "off":
            continue
        refs = ["off", *LEAVE_OUT.get(name, ())]
        if name in CONTROL:
            refs.append(CONTROL[name])
        cost = evaluate(key, off, table.get(CONTROL.get(name)), metric, at)
        if name in CONTROL.values():
            cost.update(decision="observe_only")
        scores[name] = dict(
            **cost,
            pairs={
                ref: {
                    reader: changes(group[ref], group[name], reader) for reader in off["by_reader"]
                }
                for ref in refs
            },
        )
    return dict(measured=table, comparisons=scores)


def calculate(path):
    return assess(path, cohort, options=True)


def main():
    result = report("candidates", calculate, __doc__)
    for key, cell in result["cells"].items():
        print(key)
        for name, row in cell["measured"].items():
            print(
                name,
                row["us"]["record"],
                row["us"]["write"],
                row["records_late"],
                row["commands_late"],
                cell["comparisons"].get(name, {}).get("decision", "baseline"),
            )


if __name__ == "__main__":
    main()
