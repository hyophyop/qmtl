"""Replay a consumer's committed observations without racing copies a second time."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

from .market_plan import Market, positive
from .market_stream import Hold, Pick, Reason
from .transport import Failure, fields, natural

Clock = Callable[[], int]
BATCH = 64


def recovery(start: int | None = None, through: int | None = None) -> Failure:
    return Failure("recovery_required", stage="market", context={"from": start, "through": through})


@dataclass(frozen=True, slots=True)
class Interruption:
    hold: Hold
    at_us: int
    evidence: Pick | None = None
    skipped: int = 0

    def __post_init__(self):
        if not isinstance(self.hold, Hold) or self.hold.reason not in {
            Reason.CONFLICT,
            Reason.SESSION,
            Reason.OVERFLOW,
            Reason.LOST,
            Reason.RESTART,
            Reason.POLICY,
        }:
            raise recovery()
        natural(self.at_us)
        natural(self.skipped)
        if self.hold.reason == Reason.OVERFLOW:
            end = self.hold.until
            if (
                end is None
                or not 0 < self.skipped <= end - self.hold.start + 1
                or (self.skipped == 1) != (end == self.hold.start)
            ):
                raise recovery()
        elif self.skipped:
            raise recovery()
        if self.hold.sealed != (self.evidence is not None):
            raise recovery()
        if self.evidence and (
            self.at_us < self.evidence.checked_us or self.hold.start != self.evidence.quote.update
        ):
            raise recovery()

    @classmethod
    def omission(cls, pick: Pick, previous: Interruption | None = None) -> Interruption:
        u = pick.quote.update
        if previous is None:
            return cls(Hold(Reason.OVERFLOW, u, u), pick.checked_us, skipped=1)
        if not previous.skipped or previous.hold.until >= u:
            raise recovery()
        return cls(
            Hold(Reason.OVERFLOW, previous.hold.start, u),
            previous.at_us,
            skipped=previous.skipped + 1,
        )

    def wire(self) -> dict:
        return dict(
            **self.hold.wire(),
            **({"skipped": self.skipped} if self.skipped else {}),
            at_us=self.at_us,
            evidence=self.evidence.wire() if self.evidence else None,
        )

    @classmethod
    def parse(cls, obj: dict) -> Interruption:
        fields(obj, {"reason", "from", "through", "at_us", "evidence"}, {"skipped"})
        return cls(
            Hold(Reason(obj["reason"]), obj["from"], obj["through"]),
            obj["at_us"],
            Pick.parse(obj["evidence"]) if obj["evidence"] is not None else None,
            obj.get("skipped", 0),
        )


@dataclass(frozen=True, slots=True)
class Decision:
    update: int
    order: int
    applied_us: int
    completed_us: int
    send_check_us: int
    expires_us: int
    outcome: str

    def __post_init__(self):
        natural(self.update)
        positive(self.order)
        if (
            not natural(self.applied_us)
            <= natural(self.completed_us)
            <= natural(self.send_check_us)
        ):
            raise recovery()
        natural(self.expires_us, upper=2**64 - 1)
        if self.outcome not in ("wide", "narrow", "expired"):
            raise recovery()

    def wire(self) -> dict:
        return dict(
            update=self.update,
            order=self.order,
            applied_us=self.applied_us,
            completed_us=self.completed_us,
            send_check_us=self.send_check_us,
            expires_us=self.expires_us,
            outcome=self.outcome,
        )

    @classmethod
    def parse(cls, raw: dict) -> Decision:
        fields(
            raw,
            {
                "update",
                "order",
                "applied_us",
                "completed_us",
                "send_check_us",
                "expires_us",
                "outcome",
            },
        )
        return cls(**raw)


def observe(plan: Market, pick: Pick, order: int, clock: Clock) -> Decision:
    applied = clock()
    outcome = pick.decision(at_us=applied, ttl_us=plan.ttl_us, minimum_bps=plan.minimum_bps)
    done = clock()
    # A read-only spread decision never crosses an order boundary.
    return Decision(
        pick.quote.update, order, applied, done, clock(), pick.received_us + plan.ttl_us, outcome
    )


Event = Pick | Decision | Interruption
EVENT_TYPES = {"pick": Pick, "apply": Decision, "hold": Interruption}


@dataclass(frozen=True, slots=True)
class Observation:
    pick: Pick
    decision: Decision

    def wire(self) -> dict:
        return {**self.pick.wire(), **self.decision.wire(), "send": "research_only"}


@dataclass(frozen=True, slots=True)
class History:
    latest: Observation | None = None
    pending: tuple[Pick, ...] = ()
    interruption: Interruption | None = None
    skipped: int = 0
    # A later disconnect can replace the visible reason for the hold, but
    # never makes an already skipped ID eligible for snapshot recovery.
    omitted_through: int | None = None

    @property
    def position(self) -> int | None:
        return self.latest.decision.update if self.latest else None

    @property
    def frontier(self) -> int | None:
        if self.pending:
            return self.pending[-1].quote.update
        return self.omitted_through if self.omitted_through is not None else self.position

    @property
    def count(self) -> int:
        return self.latest.decision.order if self.latest else 0

    def append(self, plan: Market, name: str, event: Event) -> History:
        """Validate an append and replay with precisely the same transition."""
        if self.interruption and self.interruption.hold.sealed:
            raise recovery(self.interruption.hold.start)
        if isinstance(event, Interruption):
            if self.pending or (event.evidence and event.evidence.quote.name != name):
                raise recovery(self.frontier)
            if event.skipped and self.frontier is not None and event.hold.start <= self.frontier:
                raise recovery(self.frontier)
            return replace(
                self,
                interruption=event,
                skipped=self.skipped + event.skipped,
                omitted_through=event.hold.until if event.skipped else self.omitted_through,
            )
        if isinstance(event, Pick):
            if event.quote.name != name or len(self.pending) >= BATCH:
                raise recovery(self.frontier)
            if self.frontier is not None and event.quote.update <= self.frontier:
                raise recovery(self.frontier)
            previous = (
                self.pending[-1] if self.pending else self.latest.pick if self.latest else None
            )
            if previous and (
                previous.session != event.session or event.checked_us < previous.checked_us
            ):
                raise recovery(self.frontier)
            return replace(self, pending=(*self.pending, event))
        if not self.pending:
            raise recovery(self.position)
        pick, *tail = self.pending
        if (
            event.order != self.count + 1
            or event.update != pick.quote.update
            or event.applied_us < pick.checked_us
            or self.latest
            and event.applied_us < self.latest.decision.send_check_us
            or event.expires_us != pick.received_us + plan.ttl_us
            or event.outcome
            != pick.decision(
                at_us=event.applied_us, ttl_us=plan.ttl_us, minimum_bps=plan.minimum_bps
            )
        ):
            raise recovery(pick.quote.update)
        return History(Observation(pick, event), tuple(tail), skipped=self.skipped)

    def status(self, *, at_us: int, active: bool) -> dict:
        last = self.latest
        if self.interruption:
            state = self.interruption.hold.reason.value
        elif not active:
            state = "inactive"
        elif last is None:
            state = "waiting_input"
        elif at_us >= last.decision.expires_us or at_us < last.decision.applied_us:
            state = "expired"
        else:
            state = last.decision.outcome
        return dict(
            position=self.position,
            decision_count=self.count,
            state=state,
            observable=state in ("wide", "narrow"),
            expires_us=last.decision.expires_us if last else None,
            pending=len(self.pending),
            skipped=self.skipped,
            hold=self.interruption.hold.wire() if self.interruption else None,
        )
