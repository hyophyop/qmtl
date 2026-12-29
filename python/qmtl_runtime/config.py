"""Parse service settings once. No inherited default addresses or discovery."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from .requirements import AMOUNT_STATE, OBSERVED, OUTPUTS
from .review_capabilities import ReviewCapabilities
from .tls import ServerCertificate
from .transport import Address, Channel, Failure, fields, identifier

PROTOCOL = 2
COMPARISON = "trace-compare@1"
FEATURES = (
    "d1@1",
    "trace@1",
    COMPARISON,
    "generation@1",
    "strategy@2",
    "strategy@3",
    "strategy-events@1",
    "strategy-reactions@1",
    "strategy-call-sharing@1",
    "strategy-bar-age@1",
    "operations@1",
    OBSERVED,
    AMOUNT_STATE,
    OUTPUTS,
    "authoring@1",
    "recording@1",
    "order-preview@1",
    "campaign@1",
    "portfolio@1",
    "forecast@1",
    "market-receive@1",
)
SERVICES = ("world", "events", "dag", "gateway")
COMPONENTS = ("questdb", *SERVICES)
MODES = ("pseudo-distributed", "distributed")
NEEDS = {
    "gateway": ("dag", "world"),
    "dag": ("events", "world"),
    "events": ("questdb",),
    "world": (),
}
ACTIONS = {
    "publish",
    "analyze",
    "lookup",
    "promote",
    "order",
    "evaluate",
    "simulate",
    "withdraw",
    "campaign",
    "fit",
    "forecast",
    "grade",
    "receive",
}


def mode_name(mode: str) -> str:
    if mode not in MODES:
        raise Failure("invalid_configuration", stage="mode")
    return mode


def credential(raw: str) -> str:
    if not isinstance(raw, str) or not re.fullmatch(r"[A-Za-z0-9_-]{24,128}", raw):
        raise Failure("invalid_configuration", stage="credential")
    return raw


@dataclass(frozen=True, repr=False, slots=True)
class Settings:
    role: str
    project: str
    mode: str
    root: Path
    kernel: Path
    bind: Address
    incoming: dict[str, str]
    dependencies: dict[str, Address]
    keys: dict[str, str]
    feed: str
    operator: str | None
    custody: str
    tls: ServerCertificate | None = None
    artifact: str | None = None
    diagnostics: bool = False
    review: ReviewCapabilities = ReviewCapabilities()

    @classmethod
    def parse(cls, raw: dict) -> Settings:
        fields(
            raw,
            {
                "role",
                "project",
                "custody",
                "mode",
                "root",
                "kernel",
                "bind",
                "incoming",
                "dependencies",
                "keys",
                "feed",
            },
            {"operator", "tls", "diagnostics", "review_capabilities"},
        )
        diagnostics = raw.get("diagnostics", False)
        if type(diagnostics) is not bool or (diagnostics and "operator" not in raw):
            raise Failure("invalid_configuration", stage="diagnostics")
        role = identifier(raw["role"])
        review = ReviewCapabilities()
        if "review_capabilities" in raw:
            if role != "world":
                raise Failure("invalid_configuration", stage="review")
            review = ReviewCapabilities.read(raw["review_capabilities"])
        if role not in SERVICES or raw["feed"] not in ("guided", "continuous"):
            raise Failure("invalid_configuration", stage="service")
        deps = {
            k: Address.parse(v) for k, v in fields(raw["dependencies"], set(NEEDS[role])).items()
        }
        keys = {k: credential(v) for k, v in fields(raw["keys"], set(deps) - {"questdb"}).items()}
        incoming = raw["incoming"]
        if not isinstance(incoming, dict) or not incoming:
            raise Failure("invalid_configuration", stage="incoming")
        incoming = {identifier(subject): credential(value) for subject, value in incoming.items()}
        operator = credential(raw["operator"]) if "operator" in raw else None
        if len(set(incoming.values())) != len(incoming) or operator in incoming.values():
            raise Failure("invalid_configuration", stage="identity")
        addr = Address.parse(raw["bind"])
        tls = ServerCertificate.parse(raw["tls"]) if "tls" in raw else None
        if tls and (role != "gateway" or raw["mode"] != "distributed" or addr.scheme != "https"):
            raise Failure("invalid_configuration", stage="tls")
        if not tls and (addr.scheme != "http" or addr.host != "127.0.0.1"):
            raise Failure("invalid_configuration", stage="bind")
        if not all(
            isinstance(raw[k], str) and Path(raw[k]).is_absolute() for k in ("kernel", "root")
        ):
            raise Failure("invalid_configuration", stage="path")
        return cls(
            role,
            identifier(raw["project"]),
            mode_name(raw["mode"]),
            Path(raw["root"]),
            Path(raw["kernel"]),
            addr,
            incoming,
            deps,
            keys,
            raw["feed"],
            operator,
            identifier(raw["custody"]),
            tls,
            diagnostics=diagnostics,
            review=review,
        )

    def channel(self, role: str) -> Channel:
        return Channel(
            self.dependencies[role],
            self.keys[role],
            self.project,
            timeout=5,
            artifact=self.artifact,
        )

    def authenticate(self, project: str, auth: str, admin: bool) -> str:
        if project == self.project:
            credentials = (
                {"operator": self.operator}
                if admin and self.operator
                else {}
                if admin
                else self.incoming
            )
            for subject, value in credentials.items():
                if secrets.compare_digest(auth.encode(), ("Bearer " + value).encode()):
                    return subject
        raise Failure("unauthorized", stage="authentication")

    def identity(self) -> dict:
        return {
            "project": self.project,
            "mode": self.mode,
            "service": self.role,
            "protocol": PROTOCOL,
            "features": list(FEATURES),
            "artifact": self.artifact,
            "owner": "project" if self.mode == MODES[0] else "operator",
        }


def validate_peer(req: Channel, target: str, mode: str) -> dict:
    reply = req.call({"op": "health"})
    if (reply.get("project"), reply.get("mode"), reply.get("service")) != (
        req.project,
        mode,
        target,
    ):
        raise Failure("configuration_mismatch", stage=target)
    if reply.get("protocol") != PROTOCOL:
        raise Failure("unsupported_protocol", stage=target)
    if reply.get("kernel") is not True:
        raise Failure("kernel_unavailable", stage=target)
    return reply
