"""Immutable declarations for the finite, research-only bid rise study."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
import hashlib
import re

from qmtl_runtime.transport import Failure, encode, fields, identifier, natural


def _check(ok: bool, code: str = "invalid_input"):
    if not ok:
        raise Failure(code, stage="forecast")


def _positive(value: int):
    _check(natural(value) > 0)


@dataclass(frozen=True, slots=True)
class Series:
    market: str
    series: str
    version: int

    def __post_init__(self):
        identifier(self.market)
        identifier(self.series)
        _positive(self.version)


@dataclass(frozen=True, slots=True)
class Quote:
    seq: int
    event_ms: int
    received_ms: int
    applied_ms: int
    bid_ticks: int
    ask_ticks: int

    def __post_init__(self):
        for value in self.row():
            natural(value)
        _check(
            self.seq > 0
            and self.event_ms <= self.received_ms <= self.applied_ms
            and 0 < self.bid_ticks < self.ask_ticks,
            "invalid_quote",
        )

    def row(self) -> list[int]:
        return [
            self.seq,
            self.event_ms,
            self.received_ms,
            self.applied_ms,
            self.bid_ticks,
            self.ask_ticks,
        ]


@dataclass(frozen=True, slots=True)
class Feature:
    """Bounded observable expressions. Targets cannot be constructed here."""

    op: str = "spread"
    args: tuple[Feature | int, ...] = ()

    def __post_init__(self):
        _check(isinstance(self.args, tuple), "invalid_feature")
        if self.op == "ticks" and len(self.args) == 1:
            natural(self.args[0])
            return
        arity = {"spread": 0, "maximum": 2, "integer": 1, "stored": 1}
        _check(
            isinstance(self.op, str)
            and arity.get(self.op) == len(self.args)
            and all(isinstance(x, Feature) for x in self.args)
            and self.depth() <= 8,
            "invalid_feature",
        )

    def depth(self) -> int:
        return 1 + max((v.depth() for v in self.args if isinstance(v, Feature)), default=0)

    def wire(self) -> list:
        return [self.op + "@1", *(v.wire() if isinstance(v, Feature) else v for v in self.args)]


def _hex(value: str, length: int) -> bool:
    return isinstance(value, str) and len(value) == length and bool(re.fullmatch("[0-9a-f]+", value))


@dataclass(frozen=True, slots=True)
class _Reference:
    run: str
    digest: str

    def __post_init__(self):
        _check(_hex(self.run, 32) and _hex(self.digest, 64), "invalid_reference")


def _from_run(reply: dict, kind: str) -> dict:
    try:
        _check(
            reply["receipt"]["action"] == kind
            and reply["progress"]["complete"] is True
            and reply["grant"]["read"] is True
            and reply["grant"]["trade"] is False
            and matches(reply["receipt"], reply["progress"]),
            "invalid_reference",
        )
        return reply["progress"]["reference"]
    except (KeyError, TypeError, AttributeError):
        raise Failure("invalid_reference", stage="forecast") from None


class Model(_Reference):
    __slots__ = ()

    @classmethod
    def from_run(cls, reply: dict) -> Model:
        return cls(**_from_run(reply, "fit"))


class Prediction(_Reference):
    __slots__ = ()

    @classmethod
    def from_run(cls, reply: dict) -> Prediction:
        return cls(**_from_run(reply, "forecast"))


@dataclass(frozen=True, slots=True)
class Fit:
    source: Series
    quotes: tuple[Quote, ...]
    completed_ms: int
    feature: Feature = Feature()

    def __post_init__(self):
        _check(isinstance(self.source, Series) and isinstance(self.feature, Feature))
        _check(
            isinstance(self.quotes, tuple)
            and 2 <= len(self.quotes) <= 256
            and all(isinstance(q, Quote) for q in self.quotes),
            "invalid_history",
        )
        _check(natural(self.completed_ms) >= self.quotes[-1].applied_ms, "future_label")
        for left, right in zip(self.quotes, self.quotes[1:]):
            _check(
                right.seq == left.seq + 1
                and right.event_ms == left.event_ms + 50
                and right.received_ms >= left.received_ms
                and right.applied_ms >= left.applied_ms,
                "invalid_history",
            )
            _check(left.applied_ms < right.event_ms, "expired_prediction")

    def wire(self) -> dict:
        return dict(
            **asdict(self.source),
            ir=1,
            kind="fit",
            method="bidRise@1",
            horizon_ms=50,
            feature=self.feature.wire(),
            completed_ms=self.completed_ms,
            quotes=[q.row() for q in self.quotes],
        )


@dataclass(frozen=True, slots=True)
class Limit:
    ticks: int
    expires_ms: int

    def __post_init__(self):
        _check(natural(self.ticks) > 0, "invalid_price")
        natural(self.expires_ms)


@dataclass(frozen=True, slots=True)
class Size:
    down_to: int
    up_to: int

    def __post_init__(self):
        _check(natural(self.down_to) <= natural(self.up_to), "invalid_policy")


@dataclass(frozen=True, slots=True)
class Policy:
    flatten_bps: int
    decrease_bps: int
    increase_bps: int
    order: Limit
    size: Size | None = None

    def __post_init__(self):
        _check(
            natural(self.flatten_bps)
            < natural(self.decrease_bps)
            < natural(self.increase_bps)
            <= 10_000
            and isinstance(self.order, Limit)
            and (self.size is None or isinstance(self.size, Size)),
            "invalid_policy",
        )

    def wire(self) -> dict:
        value = asdict(self)
        if self.size is None:
            del value["size"]
        value["order"]["kind"] = "limit"
        return dict(rule="threshold@1", **value)


class Status(StrEnum):
    LIVE = "live"
    UNKNOWN = "unknown"


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class Standing:
    status: Status
    side: Side
    lots: int
    terms: Limit

    def __post_init__(self):
        _positive(self.lots)
        _check(
            isinstance(self.status, Status)
            and isinstance(self.side, Side)
            and isinstance(self.terms, Limit),
            "invalid_order",
        )


@dataclass(frozen=True, slots=True)
class Account:
    observed_ms: int
    lots: int
    position_fills: int
    order_fills: int
    standing: Standing | None = None

    def __post_init__(self):
        for value in (self.observed_ms, self.lots, self.position_fills, self.order_fills):
            natural(value)
        _check(self.standing is None or isinstance(self.standing, Standing))

    def wire(self) -> dict:
        orders = {"fills": self.order_fills}
        if (s := self.standing) is not None:
            orders["standing"] = dict(
                status=s.status.value, side=s.side.value, lots=s.lots, **asdict(s.terms)
            )
        return dict(
            observed_ms=self.observed_ms,
            position=dict(lots=self.lots, fills=self.position_fills),
            orders=orders,
        )


@dataclass(frozen=True, slots=True)
class Forecast:
    source: Series
    model: Model
    quote: Quote
    cut_ms: int
    policy: Policy
    account: Account

    def __post_init__(self):
        _check(
            isinstance(self.source, Series)
            and isinstance(self.model, Model)
            and isinstance(self.quote, Quote)
            and isinstance(self.policy, Policy)
            and isinstance(self.account, Account)
        )
        _check(
            natural(self.cut_ms) >= max(self.account.observed_ms, self.quote.applied_ms),
            "future_input",
        )
        _check(self.cut_ms < natural(self.quote.event_ms + 50), "expired_prediction")
        _check(self.policy.order.expires_ms > self.cut_ms, "invalid_expiry")

    def wire(self) -> dict:
        return dict(
            **asdict(self.source),
            ir=1,
            kind="forecast",
            model=asdict(self.model),
            quote=self.quote.row(),
            cut_ms=self.cut_ms,
            account=self.account.wire(),
            policy=self.policy.wire(),
        )


@dataclass(frozen=True, slots=True)
class Grade:
    source: Series
    prediction: Prediction
    quote: Quote
    cut_ms: int

    def __post_init__(self):
        _check(
            isinstance(self.source, Series)
            and isinstance(self.prediction, Prediction)
            and isinstance(self.quote, Quote)
        )
        _check(natural(self.cut_ms) >= self.quote.applied_ms, "future_label")

    def wire(self) -> dict:
        return dict(
            **asdict(self.source),
            ir=1,
            kind="grade",
            prediction=asdict(self.prediction),
            quote=self.quote.row(),
            cut_ms=self.cut_ms,
        )


Study = Fit | Forecast | Grade


def digest(value) -> str:
    return hashlib.sha256(encode(value)).hexdigest()


def matches(receipt: dict, progress: dict) -> bool:
    """Reject unrelated inputs, outcomes with effects and altered audit evidence."""
    plan = receipt["plan"]
    if (
        receipt["action"] != plan["kind"]
        or not _hex(receipt["artifact"], 64)
        or not _hex(receipt["run"], 32)
        or not _hex(plan["input"], 64)
        or receipt["graph"] != digest(plan)
        or progress["trading"] is not False
        or progress["orders"] != []
    ):
        return False
    if not progress["complete"]:
        return (
            "reference" not in progress
            and "result" not in progress
            and bool(identifier(progress["stage"]))
            and bool(progress["next"])
        )
    ref = fields(progress["reference"], {"run", "digest"})
    if (
        progress["state"] != "complete"
        or not isinstance(progress["result"], dict)
        or ref["run"] != receipt["run"]
        or not _hex(ref["digest"], 64)
    ):
        return False
    if "trace" in progress:
        audit = progress["trace"]
        binding = audit["binding"]
        return (
            all(binding[k] == receipt[k] for k in ("plan", "project", "world", "run", "artifact"))
            and identifier(binding["subject"]) == binding["subject"]
            and plan["input"] == digest(audit["input"])
            and ref["digest"] == digest(dict(binding=binding, result=progress["result"]))
        )
    return True
