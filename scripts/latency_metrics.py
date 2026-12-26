"""Pure latency accounting. Independent required sends survive disappearance from the log."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

from .latency_inputs import EXPECTED, LOAD


def nearest(values, p, q):
    if not values:
        return None
    if not 0 < p <= q:
        raise ValueError("invalid percentile")
    return sorted(values)[(len(values) * p - 1) // q]


def distribution(samples):
    values = sorted(samples)
    n = len(values)

    def rank(p):
        return values[(p * n - 1) // 1000] if n else None

    return {
        "n": n,
        "p50": rank(500),
        "p95": rank(950),
        "p99": rank(990),
        "p999": rank(999) if n >= LOAD["min_p999"] else None,
        "max": rank(1000),
    }


@dataclass(frozen=True)
class Outcome:
    action: str
    elapsed_ns: int | None
    next_ns: int | None
    issued: bool

    def __post_init__(self):
        if self.action not in LOAD["internal_us"] or any(
            t is not None and t < 0 for t in (self.elapsed_ns, self.next_ns)
        ):
            raise ValueError("invalid timing")
        if self.sent and self.elapsed_ns is not None and not self.issued:
            raise ValueError("completion without issue")

    @property
    def sent(self):
        return self.action in {"new", "amend", "cancel", "replace", "hedge"}

    @property
    def late(self):
        return self.elapsed_ns is None or self.elapsed_ns > 1000 * LOAD["internal_us"][self.action]


def population(rows):
    complete = [r for r in rows if r.elapsed_ns is not None]
    late = sum(r.late for r in rows)
    next_quote = [r for r in complete if r.next_ns is not None]
    return {
        **distribution(r.elapsed_ns for r in complete),
        "denominator": len(rows),
        "unissued": sum(r.sent and not r.issued for r in rows),
        "pending": sum(r.issued and r.elapsed_ns is None for r in rows),
        "missed": late,
        "miss_fraction": late / len(rows) if rows else None,
        "after_next": sum(r.elapsed_ns > r.next_ns for r in next_quote),
        "with_next": len(next_quote),
        "after_fraction": sum(r.elapsed_ns > r.next_ns for r in next_quote) / len(next_quote)
        if next_quote
        else None,
    }


def arithmetic():
    params = LOAD["tail"]
    count = params["required"]
    wait = LOAD["normal"]["period_us"] * 1000
    sent = Outcome("new", params["dispatch_us"] * 1000, wait, True)
    quiet = Outcome("none", params["ordinary_us"] * 1000, wait, False)
    drop = params["dropped"]
    partial = params["incomplete"]
    revoked = params["revoked"]
    complete = count - drop - partial
    commands = [sent] * count
    baseline = population([quiet] * (params["count"] - count) + commands)
    required = population(commands)
    missing = population(
        [sent] * complete
        + [Outcome("new", None, wait, False)] * drop
        + [Outcome("new", None, wait, True)] * partial
    )
    blocked = population([sent] * (count - revoked))
    control = EXPECTED["missing_variant"]
    if not (
        baseline["p99"] == 1000 * EXPECTED["tail_p99_us"]
        and required["p99"] == 1000 * EXPECTED["required_p99_us"]
        and required["after_next"] == required["missed"] == EXPECTED["late"]
        and missing["denominator"] == missing["missed"] == control["denominator"]
        and missing["n"] == control["complete"]
        and missing["unissued"] == control["not_dispatched"]
        and missing["pending"] == control["not_completed"]
        and blocked["denominator"] == EXPECTED["blocked_variant"]["denominator"]
        and revoked == EXPECTED["blocked_variant"]["blocked"]
    ):
        raise ValueError("independent tail control failed")
    return {
        "overall": baseline,
        "required": required,
        "partial": missing,
        "after_revocation": blocked,
        "justified_blocks": revoked,
    }


def handoff(samples, burst):
    arrivals = [s["receipt"] for s in samples]
    reads = [s["dequeue"] for s in samples]
    ends = [s["end"] for s in samples]
    scheduled = [s["schedule"] for s in samples]

    def peak(xs, ys):
        # Equal clock values may conceal ordering. Count intervals [start,end).
        return max([0, *(i + 1 - bisect_right(ys, t) for i, t in enumerate(xs))])

    waits = [b - a for a, b in zip(arrivals, reads, strict=True)]
    budget = 1000 * LOAD["queue_wait_us"]
    recovery = None
    if burst:
        i = LOAD["burst"]["simultaneous"]
        first = arrivals[i]
        if ends[i - 1] <= first:
            recovery = 0
        else:
            recovery = next(
                (ends[j] - first for j in range(i, len(ends) - 1) if ends[j] < arrivals[j + 1]), None
            )
    base = scheduled[0]
    intervals = []
    step = 1_000_000_000
    for t in range(base + step, max(ends) + step + 1, step):
        # Schedule, receive, release to worker, complete and oldest age as of t.
        delta = [
            bisect_right(v, t) - bisect_right(v, t - step) for v in (scheduled, arrivals, reads, ends)
        ]
        if t == base + step:
            delta = [bisect_right(v, t) for v in (scheduled, arrivals, reads, ends)]
        start = bisect_right(reads, t)
        age = t - arrivals[start] if start < bisect_right(arrivals, t) else 0
        intervals.append([*delta, age])
    return {
        "wait": distribution(waits),
        "over": sum(x > budget for x in waits),
        "input_lag": distribution(s["receipt"] - s["schedule"] for s in samples),
        "max_pending": peak(arrivals, ends),
        "max_waiting": peak(arrivals, reads),
        "max_pre_relay": peak(arrivals, [s["relay"] for s in samples]),
        "max_since_schedule": peak(scheduled, ends),
        "oldest_ns": max(waits),
        "intervals": intervals,
        "burst_recovery_ns": recovery,
        "recovered": (recovery is not None and recovery <= LOAD["recovery_us"] * 1000)
        if burst
        else None,
        "drain_after_last_ns": ends[-1] - arrivals[-1],
    }


def resource(raw):
    head = raw["header"]
    end = raw["footer"]
    initial = head["before"]
    final = end["after"]
    rows = raw["samples"]
    # Last observed RTS heap in use, integrated over elapsed time. Not RSS.
    boundaries = [end["begin"], *[s["end"] for s in rows], end["end"]]
    memory = [initial["memory"], *[s["memory"] for s in rows]]
    total = sum(
        (b - a) * size for a, b, size in zip(boundaries[:-1], boundaries[1:], memory, strict=True)
    )
    differences = [r["gc_elapsed"] for r in rows]
    return {
        **raw["cost"],
        "parse_ns": head["parsed"] - head["start"],
        "prepare_ns": head["ready"] - head["parsed"],
        "preparation_cpu_ns": initial["cpu"] - head["initial"]["cpu"],
        "execution_ns": end["end"] - end["begin"],
        "cpu_ns": final["cpu"] - initial["cpu"],
        "inbound_bytes": head["input_bytes"],
        "startup_bytes": head["config_bytes"],
        "max_heap_bytes": final["max_memory"],
        "heap_byte_seconds": total // 10**9,
        "live_before": initial["live"],
        "live_after": end["collected"]["live"],
        "gc_pause_ns": final["gc_time"] - initial["gc_time"],
        "collections": final["gc"] - initial["gc"],
        "gc_during_worker": sum(s["gc_inside"] for s in rows),
        "gc_gaps": distribution(
            y - x for x, y in zip([initial["gc_time"]] + differences, differences) if y > x
        ),
        "allocated_bytes": end["collected"]["allocated"] - initial["allocated"],
        "worker_allocated_bytes": sum(s["alloc"] for s in rows),
        "copied_by_gc": final["copied"] - initial["copied"],
    }
