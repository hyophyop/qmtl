"""Build a host-local research wheel from the tested binaries and SDK sources."""

from __future__ import annotations

import argparse
import base64
import hashlib
from pathlib import Path
import os
import platform
import stat
import subprocess
import sysconfig
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
NAME = "qmtl_research"
VERSION = "0.1.0"
INFO = f"{NAME}-{VERSION}.dist-info"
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


def build(output: Path) -> Path:
    kernel = Path(
        subprocess.check_output(["cabal", "list-bin", "exe:qmtl-kernel"], text=True, cwd=ROOT).strip()
    )
    jar = module_path()
    tag = wheel_tag()
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"{NAME}-{VERSION}-{tag}.whl"
    record = []
    with ZipFile(dest, "w", compression=ZIP_DEFLATED, compresslevel=3) as archive:

        def add(name: str, data: bytes, executable=False):
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            record.append(f"{name},sha256={digest},{len(data)}\n")
            member = ZipInfo(name)
            member.compress_type = ZIP_DEFLATED
            member.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
            archive.writestr(member, data)

        for package in ("qmtl", "qmtl_runtime"):
            for src in sorted((ROOT / "python" / package).rglob("*.py")):
                add(src.relative_to(ROOT / "python").as_posix(), src.read_bytes())
        add("qmtl_runtime/_bin/qmtl-kernel", kernel.read_bytes(), True)
        add("qmtl_runtime/_bin/questdb.jar", jar.read_bytes())
        add(
            f"{INFO}/licenses/questdb-third-party.txt",
            jar.with_name("THIRD_PARTY_LICENSES.txt").read_bytes(),
        )
        add(
            f"{INFO}/METADATA",
            (
                f"Metadata-Version: 2.3\nName: qmtl-research\nVersion: {VERSION}\n"
                "Requires-Python: >=3.11\nSummary: QMTL local data runtime and research SDK\n\n"
            ).encode(),
        )
        add(
            f"{INFO}/WHEEL",
            (f"Wheel-Version: 1.0\nGenerator: qmtl\nRoot-Is-Purelib: false\nTag: {tag}\n").encode(),
        )
        add(
            f"{INFO}/entry_points.txt",
            b"[console_scripts]\nqmtl=qmtl.cli:main\nqmtl-runtime=qmtl_runtime.owner:main\n",
        )
        archive.writestr(ZipInfo(f"{INFO}/RECORD"), ("".join(record) + f"{INFO}/RECORD,,\n").encode())
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    print(build(parser.parse_args().out))
