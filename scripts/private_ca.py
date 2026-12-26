"""Short-lived private test issuer. No machine trust store changes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess


@dataclass(frozen=True)
class TestListener:
    chain: Path
    key: Path
    ca: Path

    def args(self, host="127.0.0.1"):
        return [
            "--tls-cert",
            self.chain,
            "--tls-key",
            self.key,
            "--tls-ca",
            self.ca,
            "--tls-host",
            host,
        ]


def issuer(root: Path) -> TestListener:
    root.mkdir(mode=0o700)

    def openssl(*params):
        subprocess.run(
            ["openssl", *params],
            cwd=root,
            check=True,
            timeout=60,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

    openssl(
        "req",
        "-new",
        "-x509",
        "-days",
        "1",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-keyout",
        "ca.key",
        "-out",
        "ca.pem",
        "-subj",
        "/CN=Private QMTL rehearsal",
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-addext",
        "keyUsage=critical,keyCertSign,cRLSign",
    )
    openssl(
        "req",
        "-new",
        "-nodes",
        "-newkey",
        "rsa:2048",
        "-keyout",
        "gateway.key",
        "-out",
        "gateway.csr",
        "-subj",
        "/CN=localhost",
    )
    ext = root / "server.ext"
    ext.write_text(
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\nsubjectAltName=IP:127.0.0.1,DNS:localhost,DNS:host.docker.internal\n"
    )
    openssl(
        "x509",
        "-req",
        "-in",
        "gateway.csr",
        "-CA",
        "ca.pem",
        "-CAkey",
        "ca.key",
        "-CAcreateserial",
        "-out",
        "gateway.crt",
        "-days",
        "1",
        "-sha256",
        "-extfile",
        ext.name,
    )
    (root / "gateway.key").chmod(0o600)
    (root / "ca.key").unlink()
    return TestListener(root / "gateway.crt", root / "gateway.key", root / "ca.pem")
