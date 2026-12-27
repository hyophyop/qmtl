"""Construct immutable world submissions without touching a session or account."""

from __future__ import annotations

from dataclasses import dataclass, field

from qmtl_runtime.data_ref import DataRef
from qmtl_runtime.requirements import history_for
from qmtl_runtime.transport import Failure, identifier

from .campaign import Backfill, Campaign, Execution, Load, review_fields
from .strategy import Placement, Recording, Strategy, Trial, TrialKind
from .strategy_features import required

evaluate = TrialKind.EVALUATE
simulate = TrialKind.SIMULATE
worker = Placement.WORKER
auto = "auto"


@dataclass(frozen=True, slots=True)
class Review:
    account: str
    slot: str
    backfill: Backfill = field(default_factory=Backfill)
    execution: Execution = Execution.PAPER
    load: Load = field(default_factory=Load)

    def __post_init__(self):
        identifier(self.account)
        if identifier(self.slot) in ("common", "unassigned"):
            raise Failure("invalid_scope", stage="slot")
        if (
            not isinstance(self.backfill, Backfill)
            or not isinstance(self.execution, Execution)
            or not isinstance(self.load, Load)
        ):
            raise Failure("invalid_input", stage="campaign")


def campaign(
    account: str,
    slot: str,
    *,
    backfill: Backfill = Backfill(),
    execution: Execution = Execution.PAPER,
    load: Load = Load(),
):
    return Review(account, slot, backfill, execution, load)


def source(data):
    if data is None:
        return None
    if isinstance(data, Recording):
        return data.wire()
    if isinstance(data, DataRef):
        return str(data)
    if isinstance(data, str):
        return str(DataRef.parse(data)) if "@" in data else identifier(data)
    raise Failure("invalid_reference", stage="data")


def declaration(strategy):
    if not isinstance(strategy, Strategy):
        raise Failure("invalid_input", stage="strategy")
    return strategy.wire()


def explain(strategy):
    """Inspect a declaration offline. Availability and build require world authority."""
    graph = declaration(strategy)
    return dict(
        strategy=graph,
        history=history_for(graph),
        required_features=[[use.feature, use.consumer] for use in required(graph)],
        triggers=graph["triggers"],
        world=None,
        build=None,
        placement=None,
        trade=False,
    )


def _choose(provided, prior):
    if prior is not None and provided is not None and provided != prior:
        raise Failure("conflicting_options", stage="request")
    return prior if provided is None else provided


def draft(strategy, *, data=None, action=None, placement=None, require_latency=None, artifact=None):
    if isinstance(strategy, (Trial, Campaign)):
        prior = strategy
        strategy = prior.strategy
        selected = (
            prior.kind
            if isinstance(prior, Trial)
            else Review(prior.account, prior.slot, prior.backfill, prior.execution, prior.load)
        )
        action = _choose(action, selected)
        data = _choose(data, prior.recording)
        placement = _choose(placement, prior.placement)
        artifact = _choose(artifact, prior.artifact)
        if isinstance(prior, Trial):
            require_latency = _choose(require_latency, prior.require_latency)
    graph = declaration(strategy)
    action = evaluate if action is None else action
    placement = auto if placement is None else placement
    if require_latency is not None and type(require_latency) is not bool:
        raise Failure("invalid_input", stage="latency")
    if not isinstance(placement, str) or placement not in ("auto", "worker", "local"):
        raise Failure("unsupported_capability", stage="placement")
    if isinstance(action, Review):
        require_latency = _choose(require_latency, action.load.budget_us is not None)
        details = review_fields(
            graph["markets"][0],
            action.account,
            action.slot,
            action.backfill,
            action.execution,
            action.load,
        )
    elif isinstance(action, str) and action in (evaluate, simulate):
        details = {"kind": str(action)}
    else:
        raise Failure("unsupported_capability", stage="action")
    return dict(
        **details,
        strategy=graph,
        source=source(data),
        placement=str(placement),
        latency="required" if require_latency else "exploratory",
        artifact="current" if artifact is None else identifier(artifact),
    )
