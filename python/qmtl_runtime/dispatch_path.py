"""Physical proof for a single consumed command. No order or connection effects."""

from __future__ import annotations

from dataclasses import dataclass

from .transport import Failure, fields, identifier, natural


@dataclass(frozen=True, slots=True)
class Attempt:
    """Connection IDs may repeat across pools and generations. Commands may not."""

    command: str
    plan: int
    pool: str
    connection: str
    generation: int
    stream: int
    number: int

    def __post_init__(self):
        for name in self.command, self.pool, self.connection:
            identifier(name)
        for n in self.plan, self.generation, self.stream, self.number:
            if not natural(n):
                raise Failure("invalid_input", stage="dispatch")

    def wire(self):
        return dict(
            command=self.command,
            plan=self.plan,
            pool=self.pool,
            connection=self.connection,
            generation=self.generation,
            stream=self.stream,
            number=self.number,
        )

    @classmethod
    def parse(cls, value):
        return cls(
            **fields(
                value, {"command", "plan", "pool", "connection", "generation", "stream", "number"}
            )
        )

    def check(self, event: dict):
        cmd = event.get("command")
        if event.get("type") != "send" or not isinstance(cmd, dict):
            raise Failure("invalid_input", stage="dispatch")
        target = cmd.get("request") if cmd.get("action") == "new" else cmd
        if not isinstance(target, dict) or target.get("id") != self.command:
            raise Failure("request_conflict", stage="dispatch")


@dataclass(frozen=True, slots=True)
class Issued:
    """An observation of the committed dispatch. It cannot yield sendable bytes."""

    key: str
    attempt: Attempt
    fingerprint: str
    order: str
    owner_epoch: int
    order_reserved: int
    account_reserved: int

    @classmethod
    def restore(cls, key: str, path: Attempt, record: dict):
        if record["command"]["id"] != path.command:
            raise Failure("recovery_required", stage="dispatch")
        return cls(
            key,
            path,
            record["digest"],
            record["order"]["id"],
            record["epoch"],
            record["order"]["reserved"],
            record["reserved"],
        )
