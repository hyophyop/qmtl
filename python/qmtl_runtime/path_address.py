"""E6 address evidence at reconnect. The official host remains the TLS name."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from ipaddress import IPv4Address, IPv6Address

from .path_policy import Capacity, Observed, _check
from .transport import natural

IP = IPv4Address | IPv6Address
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


class Role(str, Enum):
    MARKET = "market"
    ORDER = "order"


@dataclass(frozen=True, slots=True)
class Endpoint:
    hostname: str
    role: Role

    def __post_init__(self):
        _check(isinstance(self.hostname, str) and len(self.hostname) <= 253)
        labels = self.hostname.split(".")
        _check(len(labels) > 1 and all(LABEL.fullmatch(part) for part in labels))
        _check(not labels[-1].isdigit() and isinstance(self.role, Role))


@dataclass(frozen=True, slots=True)
class Resolution:
    endpoint: Endpoint
    addresses: frozenset[IP]
    resolved_us: int
    expires_us: int

    def __post_init__(self):
        _check(isinstance(self.endpoint, Endpoint))
        _check(isinstance(self.addresses, frozenset) and bool(self.addresses))
        _check(all(isinstance(address, IP) for address in self.addresses))
        _check(natural(self.resolved_us) < natural(self.expires_us))


@dataclass(frozen=True, slots=True)
class Score:
    endpoint: Endpoint
    address: IP
    verified_name: str | None
    evidence: Observed
    first_valid_savings_us: int
    setup_savings_us: int

    def __post_init__(self):
        _check(isinstance(self.endpoint, Endpoint) and isinstance(self.address, IP))
        _check(self.verified_name is None or isinstance(self.verified_name, str))
        _check(isinstance(self.evidence, Observed))
        _check(type(self.first_valid_savings_us) is int and type(self.setup_savings_us) is int)


def candidate(
    official: Endpoint,
    dns: Resolution,
    score: Score,
    attempts: Capacity,
    *,
    reconnect: bool,
    plan: int,
    generation: int,
    now_us: int,
) -> bool:
    """A shorter handshake by itself does not qualify a destination."""
    _check(isinstance(official, Endpoint) and isinstance(dns, Resolution))
    _check(isinstance(score, Score) and isinstance(attempts, Capacity))
    _check(type(reconnect) is bool)
    return (
        reconnect
        and official == score.endpoint == dns.endpoint
        and score.verified_name == official.hostname
        and score.address in dns.addresses
        and dns.resolved_us <= natural(now_us) < dns.expires_us
        and score.evidence.current(now_us, plan, generation)
        and attempts.scope == "attempts"
        and attempts.fits(1)
        and score.first_valid_savings_us > 0
    )
