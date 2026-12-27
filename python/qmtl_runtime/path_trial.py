"""Bound the interpretation of an isolated technique trial. No environment effects."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType

from .market_plan import MAX_CONNECTIONS, positive
from .path_cost import Evaluation, Evidence, Window
from .path_policy import Observed, _check
from .transport import identifier, natural


@dataclass(frozen=True, slots=True)
class Technique:
    bottleneck: str
    guard: str


# Names of the measured cause and the additional rollback metric in the experiment plan.
TECHNIQUES = MappingProxyType(
    {
        "N01": Technique("connect", "exhausted_attempts"),
        "N02": Technique("unacked_send", "false_terminations"),
        "N03": Technique("unsent_backlog", "cancel_wait_us"),
        "N04": Technique("multi_record_body", "record_count"),
        "N05": Technique("tls_transmit", "tls_failures"),
        "N06": Technique("receive_queue", "oldest_quote_us"),
        "N07": Technique("packet_cpu", "first_valid_us"),
        "N08": Technique("receive_completions", "framing_errors"),
        "N09": Technique("send_attribution", "ambiguous_bytes"),
        "N10": Technique("queue_wakeups", "lost_wakeups"),
        "N11": Technique("loopback", "credential_errors"),
        "N12": Technique("timer_scan", "expiry_error_us"),
        "N13": Technique("callback_wait", "remaining_tasks"),
        "N14": Technique("gc_pause", "memory_growth"),
        "N15": Technique("checkpoint", "log_bytes"),
        "N16": Technique("json_parse", "decoder_disagreements"),
        "N17": Technique("unit_conversion", "rounding_errors"),
        "N18": Technique("write_contention", "padding_bytes"),
        "N19": Technique("cache_misses", "mixed_versions"),
        "N20": Technique("profiled_cpu", "rare_path_us"),
    }
)


class Origin(str, Enum):
    SUBSET = "fixed_subset"
    SYNTHETIC = "synthetic"
    FIELD = "physical"


class Load(str, Enum):
    NORMAL = "normal"
    BURST = "burst"
    DISCONNECT = "disconnect"


@dataclass(frozen=True, slots=True)
class Scope:
    """Different hosts, periods, interventions and loads are different experiments."""

    venue: str
    host: str
    period: str
    build: str
    workload: str
    paths: int
    load: Load
    origin: Origin

    def __post_init__(self):
        for text in (self.venue, self.host, self.period, self.build, self.workload):
            identifier(text)
        _check(positive(self.paths) <= MAX_CONNECTIONS)
        _check(isinstance(self.load, Load) and isinstance(self.origin, Origin))


@dataclass(frozen=True, slots=True)
class Detection:
    scope: Scope
    cause: str
    blocked_us: int
    supported: frozenset[str]
    observed: Observed
    training_period: str | None = None

    def __post_init__(self):
        _check(isinstance(self.scope, Scope))
        identifier(self.cause)
        _check(isinstance(self.observed, Observed))
        if self.training_period is not None:
            identifier(self.training_period)
        natural(self.blocked_us)
        _check(isinstance(self.supported, frozenset) and self.supported <= TECHNIQUES.keys())

    def candidates(self) -> tuple[str, ...]:
        if not self.blocked_us or self.scope.origin is not Origin.FIELD:
            return ()
        return tuple(
            k
            for k, item in TECHNIQUES.items()
            if k in self.supported and self.cause == item.bottleneck
        )


@dataclass(frozen=True, slots=True)
class EndpointStats:
    required: int
    unique: int
    duplicates: int
    late: int
    p99_us: int
    elapsed_us: int

    def __post_init__(self):
        _check(natural(self.late) <= natural(self.unique) <= positive(self.required))
        natural(self.duplicates)
        natural(self.p99_us)
        positive(self.elapsed_us)

    def compare(self, other: EndpointStats) -> str | None:
        if self.required != other.required:
            return "work_changed"
        if self.duplicates or self.unique != self.required:
            return "delivery"
        if self.late > other.late or self.p99_us > other.p99_us:
            return "deadline"
        if self.unique * other.elapsed_us < other.unique * self.elapsed_us:
            return "throughput"
        return None


@dataclass(frozen=True, slots=True)
class Reading:
    scope: Scope
    techniques: frozenset[str]
    cost: int
    consumers: tuple[tuple[str, EndpointStats], ...]
    peer: EndpointStats
    evidence: Evidence

    def __post_init__(self):
        _check(isinstance(self.scope, Scope))
        _check(isinstance(self.techniques, frozenset) and self.techniques <= TECHNIQUES.keys())
        natural(self.cost)
        _check(isinstance(self.consumers, tuple) and bool(self.consumers))
        for row in self.consumers:
            _check(isinstance(row, tuple) and len(row) == 2)
            identifier(row[0])
            _check(isinstance(row[1], EndpointStats))
        _check(len(dict(self.consumers)) == len(self.consumers))
        _check(isinstance(self.peer, EndpointStats) and isinstance(self.evidence, Evidence))


@dataclass(frozen=True, slots=True)
class Finding:
    reason: str
    costs: Window | None = None
    rollback_delta: int | None = None

    @property
    def retest(self):
        return self.reason == "eligible_for_retest"


_REQUIRED = frozenset(
    {
        "cpu_ns",
        "rss_bytes",
        "wire_bytes",
        "peak_queue",
        "recovery_us",
        "deadline_misses",
        "p99_us",
        "instrumentation_ns",
        "unresolved",
        "leaked_slots",
    }
)


def review(
    detection: Detection,
    technique: str,
    policy: Evaluation,
    *,
    off: Reading | None,
    observe: Reading | None,
    apply: Reading | None,
    rollback: Reading | None,
    plan: int,
    generation: int,
    now_us: int,
) -> Finding:
    """Screen one matched trial for further study. This cannot authorize activation."""
    _check(isinstance(detection, Detection) and isinstance(policy, Evaluation))
    _check(identifier(technique) in TECHNIQUES)
    if detection.scope.origin is not Origin.FIELD:
        return Finding("unmeasured")
    if not detection.observed.current(now_us, plan, generation):
        return Finding("expired_diagnosis")
    if technique == "N20" and detection.training_period in (None, detection.scope.period):
        return Finding("no_independent_period")
    if technique not in detection.candidates():
        return Finding("unsupported_or_unexplained")
    readings = (("off", off), ("observe", observe), ("apply", apply), ("rollback", rollback))
    if any(row is None for _, row in readings):
        return Finding("incomplete")
    _check(all(isinstance(row, Reading) for _, row in readings))
    limits = dict(policy.ceilings)
    required = _REQUIRED | {TECHNIQUES[technique].guard}
    if not required <= limits.keys():
        return Finding("missing_limits")
    reference = dict(off.consumers)
    for phase, row in readings:
        if row.scope != detection.scope:
            return Finding(f"{phase}_scope")
        active = frozenset({technique}) if phase == "apply" else frozenset()
        if row.techniques != active:
            return Finding(f"{phase}_intervention")
        if reason := row.evidence.refusal(policy, now_us, plan, generation):
            return Finding(f"{phase}_{reason}")
        metrics = dict(row.evidence.metrics)
        current = dict(row.consumers)
        if reference.keys() != current.keys():
            return Finding(f"{phase}_consumers")
        endpoints = (*current.values(), row.peer)
        if metrics["unresolved"] or metrics["leaked_slots"]:
            return Finding(f"{phase}_obligations")
        if metrics["deadline_misses"] != sum(r.late for r in endpoints) or metrics["p99_us"] != max(
            r.p99_us for r in endpoints
        ):
            return Finding(f"{phase}_accounting")
        for key, stat in current.items():
            if reason := stat.compare(reference[key]):
                return Finding(f"{phase}_consumer_{reason}")
        if reason := row.peer.compare(off.peer):
            return Finding(f"{phase}_peer_{reason}")
    costs = Window(off.cost, observe.cost, apply.cost)
    delta = rollback.cost - off.cost
    if delta > policy.margin:
        return Finding("rollback_regressed", costs, delta)
    if costs.savings <= 0:
        return Finding("no_net_savings", costs, delta)
    return Finding("eligible_for_retest", costs, delta)
