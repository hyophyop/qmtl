"""An author can submit evidence, but cannot attach a reviewer or a decision."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from qmtl_runtime.transport import Failure, decode, encode, fields, identifier

from .strategy import Cross, Placement, Program, Quotes, Recording, Trial, _size


class Execution(StrEnum):
    PAPER = "paper"
    REPLAY = "replay"


class Recovery(StrEnum):
    PROCESS = "process"
    HOST = "host"


@dataclass(frozen=True, slots=True)
class Load:
    interval_ms: int = 50
    burst: int = 1
    recovery: Recovery = Recovery.PROCESS
    budget_us: int | None = None

    def __post_init__(self):
        _size(self.interval_ms)
        _size(self.burst)
        if self.budget_us is not None:
            _size(self.budget_us)
        if not isinstance(self.recovery, Recovery):
            raise Failure("invalid_input", stage="campaign")


@dataclass(frozen=True, slots=True, init=False)
class Backfill:
    _payload: bytes

    def __init__(self, rows=()):
        if not isinstance(rows, (list, tuple)):
            raise Failure("invalid_input", stage="backfill")
        if len(rows) > 512:
            raise Failure("buffer_limit", stage="backfill")
        for row in rows:
            fields(row, {"at", "revision", "final", "hlc"})
        payload = encode(rows)
        decode(payload)
        object.__setattr__(self, "_payload", payload)

    @classmethod
    def read(cls, payload: bytes) -> Backfill:
        return cls(decode(payload))

    def wire(self) -> list:
        return decode(self._payload)


@dataclass(frozen=True, slots=True)
class Campaign:
    strategy: Quotes | Cross | Program
    recording: Recording
    account: str
    slot: str
    backfill: Backfill = field(default_factory=Backfill)
    placement: Placement = Placement.LOCAL
    execution: Execution = Execution.PAPER
    load: Load = field(default_factory=Load)
    artifact: str = "current"

    def __post_init__(self):
        identifier(self.account)
        if identifier(self.slot) in ("common", "unassigned"):
            raise Failure("invalid_scope", stage="slot")
        if (
            not isinstance(self.strategy, (Quotes, Cross, Program))
            or not isinstance(self.execution, Execution)
            or not isinstance(self.load, Load)
            or not isinstance(self.placement, Placement)
            or not isinstance(self.recording, Recording)
            or not isinstance(self.backfill, Backfill)
        ):
            raise Failure("invalid_input", stage="campaign")
        data = self.wire()
        rows = data["recording"]
        if (
            len(rows["events"]) > 64
            or len(rows["history"]) + len(data["backfill"]) > 512
            or len(encode(data)) > 256 * 1024
        ):
            raise Failure("buffer_limit", stage="campaign")

    def wire(self) -> dict:
        trial = Trial(
            self.strategy,
            self.recording,
            placement=self.placement,
            require_latency=self.load.budget_us is not None,
            artifact=self.artifact,
        )
        payload = trial.wire()
        return {
            **payload,
            **review_fields(
                payload["strategy"]["markets"][0],
                self.account,
                self.slot,
                self.backfill,
                self.execution,
                self.load,
            ),
        }


def review_fields(market, account, slot, backfill, execution, load):
    return {
        "kind": "campaign",
        "slot": slot,
        "account": account,
        "execution": execution.value,
        "policy": "institutional@1",
        "backfill": backfill.wire(),
        "load": {
            "feed": "recorded",
            "market": market,
            "sharing": "account",
            "rules": 1,
            "interval_ms": load.interval_ms,
            "burst": load.burst,
            "failure": load.recovery.value,
            "budget_us": load.budget_us,
        },
    }


def response_matches(progress: dict, receipt: dict) -> bool:
    """A held historical receipt cannot masquerade as new recording authority."""
    decision = progress.get("decision")
    if decision is None:
        return (
            progress["allowed"] is False
            and progress["complete"] is False
            and progress["orders"] == []
        )
    binding = progress["binding"]
    return (
        progress["trade"] is False
        and isinstance(progress["orders"], list)
        and decision["trade"] is False
        and identifier(progress["proof"])
        and type(decision["active"]) is bool
        and binding["run"] == receipt["run"]
        and binding["graph"] == receipt["graph"]
        and binding["world"] == "paper"
        and binding["project"] == receipt["project"]
        and binding["artifact"] == receipt["artifact"]
        and all(
            binding[key] == receipt["plan"][key]
            for key in ("account", "slot", "policy", "placement", "execution", "load")
        )
        and type(decision["revision"]) is int
        and decision["revision"] > 0
        and (
            not progress["allowed"]
            or (
                decision["active"]
                and progress["state"] == "reconciled"
                and decision["reason"] is None
                and decision["goal"] == "record"
                and decision["phase"] == "reconciled"
                and binding["execution"] == "paper"
            )
        )
        and (not progress["complete"] or decision["phase"] == "reconciled")
    )
