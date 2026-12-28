"""One interrupted reply and the count of matching calls in a private rehearsal."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .transport import Failure, fields, identifier, natural


@dataclass(frozen=True, slots=True)
class ReplyLoss:
    operation: str
    request_id: str | None
    missing: int | None  # None drops the entire reply.
    matches: int = 0

    def __post_init__(self):
        natural(self.matches)
        if self.operation not in ("ready", "lookup", "trace", "submit", "resume"):
            raise Failure("invalid_input", stage="rehearsal")
        if self.operation == "ready":
            if self.request_id is not None:
                raise Failure("invalid_input", stage="rehearsal")
        else:
            identifier(self.request_id)
        if self.missing is None:
            if self.operation != "submit":
                raise Failure("invalid_input", stage="rehearsal")
        elif not natural(self.missing, upper=1024):
            raise Failure("invalid_input", stage="rehearsal")

    @classmethod
    def parse(cls, body: dict) -> ReplyLoss:
        if "fault" not in body:
            fields(body, {"op", "request_id"})
            return cls("submit", body["request_id"], None)
        fault = fields(body["fault"], {"operation", "missing"})
        op = identifier(fault["operation"])
        required = {"op", "fault"} if op == "ready" else {"op", "fault", "request_id"}
        fields(body, required)
        return cls(op, body.get("request_id"), natural(fault["missing"]))

    def observe(
        self, request: dict, receipt: dict | None = None
    ) -> tuple[ReplyLoss | None, int | None]:
        """Return the next watch and omitted bytes. None withholds the entire reply."""
        key = request.get("request_id")
        if "run" in request and receipt and receipt.get("run") == request["run"]:
            key = receipt["request_id"]
        if (request["op"], key) != (self.operation, self.request_id):
            return self, 0
        if self.missing is None:
            return None, None
        return replace(self, matches=self.matches + 1), self.missing if not self.matches else 0
