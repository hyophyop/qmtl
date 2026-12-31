"""Build a host-local research wheel from the tested binaries and SDK sources."""

from __future__ import annotations

import argparse
import base64
import hashlib
from importlib.metadata import distribution
from io import BytesIO
from pathlib import Path
import os
import platform
import stat
import subprocess
import sysconfig
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.0"
JAR_SHA256 = "401538522e84038280537b8436001ff1e4886a4e81df3b2f9a9ac635c34bf2e6"


def wheel_tag() -> str:
    if platform.system() == "Darwin":
        arch = f"macosx_{platform.mac_ver()[0].split('.')[0]}_0_{platform.machine()}"
    elif platform.system() == "Linux":
        arch = sysconfig.get_platform().replace("-", "_").replace(".", "_")
    else:
        raise RuntimeError("Only the tested POSIX service owners can be packaged")
    return "py3-none-" + arch


def module_path() -> Path:
    override = os.environ.get("QMTL_QUESTDB_JAR")
    choices = (
        [Path(override)]
        if override
        else [
            ROOT / ".cache/questdb/questdb.jar",
            Path("/opt/homebrew/opt/questdb/libexec/questdb.jar"),
            Path("/usr/local/opt/questdb/libexec/questdb.jar"),
        ]
    )
    for jar in choices:
        if jar.is_file() and hashlib.sha256(jar.read_bytes()).hexdigest() == JAR_SHA256:
            return jar
    raise RuntimeError("Install the pinned module with bash scripts/install_questdb.sh .cache/questdb")


def public_receiver() -> tuple[bytes, bytes]:
    """Bundle the locked pure Python transport for offline, host-only installation."""
    package = distribution("websockets")
    license_text = package.read_text("licenses/LICENSE")
    if not license_text or not package.files:
        raise RuntimeError("The public-stream transport and license must be installed")
    payload = BytesIO()
    with ZipFile(payload, "w") as library:
        library.writestr(ZipInfo("websockets/LICENSE"), license_text)
        for member in sorted(package.files):
            if member.parts[0] == "websockets" and member.suffix == ".py":
                library.writestr(ZipInfo(member.as_posix()), member.read_binary())
    return payload.getvalue(), license_text.encode()


def build(output: Path, *, client_only: bool = False, sources: Path = ROOT / "python") -> Path:
    package = "qmtl_client" if client_only else "qmtl_research"
    distribution = package.replace("_", "-")
    info = f"{package}-{VERSION}.dist-info"
    tag = "py3-none-any" if client_only else wheel_tag()
    client_files = {
        "__init__.py", "config.py", "startup.py", "transport.py", "tls.py",
        "market_plan.py", "market_stream.py", "market_history.py", "data_ref.py",
        "requirements.py", "operation_rules.py", "review_capabilities.py",
        "campaign_lifecycle.py", "campaign_obligations.py",
        "comparison_fields.py", "comparison_reply.py", "first_result.py", "private_state.py",
    }
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"{package}-{VERSION}-{tag}.whl"
    record = []
    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:

        def add(name: str, data: bytes, executable=False):
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            record.append(f"{name},sha256={digest},{len(data)}\n")
            member = ZipInfo(name)
            member.compress_type = ZIP_DEFLATED
            member.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
            archive.writestr(member, data)

        for folder in ("qmtl", "qmtl_runtime"):
            for src in sorted((sources / folder).rglob("*.py")):
                if client_only and folder == "qmtl_runtime" and src.name not in client_files:
                    continue
                add(src.relative_to(sources).as_posix(), src.read_bytes())
        entry_points = b"[console_scripts]\nqmtl=qmtl.cli:main\n"
        if not client_only:
            kernel = Path(
                subprocess.check_output(
                    ["cabal", "list-bin", "exe:qmtl-kernel"], text=True, cwd=ROOT
                ).strip()
            )
            jar = module_path()
            receiver, license_text = public_receiver()
            add("qmtl_runtime/_bin/websockets.zip", receiver)
            add(f"{info}/licenses/websockets.txt", license_text)
            add("qmtl_runtime/_bin/qmtl-kernel", kernel.read_bytes(), True)
            add("qmtl_runtime/_bin/questdb.jar", jar.read_bytes())
            add(
                f"{info}/licenses/questdb-third-party.txt",
                jar.with_name("THIRD_PARTY_LICENSES.txt").read_bytes(),
            )
            entry_points += b"qmtl-runtime=qmtl_runtime.owner:main\n"
        add(
            f"{info}/METADATA",
            (
                f"Metadata-Version: 2.3\nName: {distribution}\nVersion: {VERSION}\n"
                "Requires-Python: >=3.11\nSummary: QMTL research client\n\n"
            ).encode(),
        )
        add(
            f"{info}/WHEEL",
            (
                f"Wheel-Version: 1.0\nGenerator: qmtl\nRoot-Is-Purelib: {str(client_only).lower()}\nTag: {tag}\n"
            ).encode(),
        )
        add(
            f"{info}/entry_points.txt",
            entry_points,
        )
        archive.writestr(ZipInfo(f"{info}/RECORD"), ("".join(record) + f"{info}/RECORD,,\n").encode())
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument(
        "--client-only", action="store_true", help="portable client for an existing Gateway"
    )
    args = parser.parse_args()
    print(build(args.out, client_only=args.client_only))
