"""Build the offline, private Rust source archive consumed by our installers.

The SDK and its attribute are unpublished path dependencies. Cargo's registry
archive rewrites a path to a crates.io dependency. Take Cargo's file lists for
both packages but keep their original manifests and common lock file.
"""

from __future__ import annotations

import gzip
import io
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

import tomllib

ROOT = Path(__file__).resolve().parents[1] / "rust/qmtl-sdk"


def sources(root: Path):
    for folder in (root, root / "operation"):
        manifest = tomllib.loads((folder / "Cargo.toml").read_text())
        name = manifest["package"]["name"]
        listing = subprocess.check_output(
            [
                "cargo",
                "package",
                "--list",
                "--locked",
                "--offline",
                "--no-verify",
                "--allow-dirty",
                "-p",
                name,
            ],
            text=True,
            cwd=root,
        )
        for line in listing.splitlines():
            if (
                line in ("Cargo.toml.orig", ".cargo_vcs_info.json")
                or folder != root
                and line == "Cargo.lock"
            ):
                continue
            path = folder / line
            if (
                not path.is_file()
                or path.is_symlink()
                or not path.resolve().is_relative_to(folder.resolve())
            ):
                raise ValueError(f"Invalid package entry for {name}")
            yield path.relative_to(root)


def package(root: Path = ROOT) -> Path:
    metadata = tomllib.loads((root / "Cargo.toml").read_text())["package"]
    stem = f"{metadata['name']}-{metadata['version']}"
    dest = root / "target/package" / (stem + ".crate")
    dest.parent.mkdir(parents=True, exist_ok=True)
    entries = sorted(sources(root))
    if len(entries) != len(set(entries)) or not {
        Path(p)
        for p in (
            "Cargo.toml",
            "Cargo.lock",
            "src/lib.rs",
            "operation/Cargo.toml",
            "operation/src/lib.rs",
        )
    }.issubset(entries):
        raise ValueError("Incomplete SDK archive")
    with TemporaryDirectory(dir=dest.parent) as temporary:
        path = Path(temporary) / dest.name
        with (
            path.open("wb") as f,
            gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0) as compressed,
        ):
            with tarfile.open(fileobj=compressed, mode="w|") as archive:
                for entry in entries:
                    data = (root / entry).read_bytes()
                    header = tarfile.TarInfo(f"{stem}/{entry.as_posix()}")
                    header.size = len(data)
                    header.mode = 0o644
                    archive.addfile(header, io.BytesIO(data))
        # Replace a prior generated bundle only after the new archive is closed.
        path.replace(dest)
    return dest


if __name__ == "__main__":
    print(package())
