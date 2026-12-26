"""Explicit TLS settings for a distributed Gateway. Internal ports stay private."""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address
from pathlib import Path
import ssl

from .transport import Address, Failure, fields


def client_context(pem: str) -> ssl.SSLContext:
    if (
        not isinstance(pem, str)
        or pem.count("-----BEGIN CERTIFICATE-----") != 1
        or "PRIVATE KEY" in pem
    ):
        raise Failure("invalid_configuration", stage="ca")
    try:
        return ssl.create_default_context(cadata=pem)
    except (ValueError, ssl.SSLError):
        raise Failure("invalid_configuration", stage="ca") from None


@dataclass(frozen=True, slots=True)
class ServerCertificate:
    chain: Path
    key: Path

    @classmethod
    def parse(cls, raw: dict) -> ServerCertificate:
        fields(raw, {"chain", "key"})
        if not all(isinstance(v, str) and Path(v).is_absolute() for v in raw.values()):
            raise Failure("invalid_configuration", stage="tls")
        return cls(Path(raw["chain"]), Path(raw["key"]))

    def __post_init__(self):
        if (
            not self.chain.is_file()
            or not self.key.is_file()
            or self.key.is_symlink()
            or self.key.stat().st_mode & 0o077
        ):
            raise Failure("invalid_configuration", stage="tls")

    def wire(self):
        return {"chain": str(self.chain), "key": str(self.key)}

    def context(self) -> ssl.SSLContext:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        try:
            ctx.load_cert_chain(self.chain, self.key, password=lambda: "")
        except (OSError, ValueError):
            raise Failure("invalid_configuration", stage="tls") from None
        return ctx


@dataclass(frozen=True, slots=True)
class Listener:
    certificate: ServerCertificate
    listen: str
    host: str
    ca: str

    @classmethod
    def configured(
        cls,
        *,
        certificate: Path | None,
        key: Path | None,
        ca: Path | None,
        host: str | None,
        listen: str | None,
    ):
        if all(v is None for v in (certificate, key, ca, host, listen)):
            return None
        if certificate is None or key is None or ca is None or not host:
            raise Failure("invalid_configuration", stage="tls")
        try:
            ip = IPv4Address(listen or "127.0.0.1")
            if ip.is_unspecified or ip.is_multicast:
                raise ValueError
            pem = ca.read_text(encoding="ascii")
        except (ValueError, OSError):
            raise Failure("invalid_configuration", stage="tls") from None
        Address("https", host, 443)
        client_context(pem)
        cert = ServerCertificate(certificate.absolute(), key.absolute())
        cert.context()
        return cls(cert, str(ip), host, pem)
