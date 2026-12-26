"""Report the compiler used by the project that produced the measured bytes."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True, slots=True)
class Compiler:
    version: str
    cabal: str
    abi: str

    @classmethod
    def parse(cls, value: dict):
        target = value["compiler"]
        version = target["id"].removeprefix("ghc-")
        if (
            target["flavour"] != "ghc"
            or target["id"] != f"ghc-{version}"
            or not all(n.isdigit() for n in version.split("."))
        ):
            raise ValueError("No GHC version in Cabal's compiler identity")
        return cls(version, value["cabal-version"], target["abi-tag"])

    def metadata(self):
        return dict(ghc=self.version, cabal=self.cabal, compiler_abi=self.abi)


def compiler_metadata(kernel: Path) -> dict:
    def cabal(*args):
        return subprocess.check_output(["cabal", *args], cwd=ROOT, text=True).strip()

    info = Compiler.parse(json.loads(cabal("path", "--compiler-info", "--output-format=json")))
    expected = Path(cabal("list-bin", "exe:qmtl-kernel"))

    def digest(path: Path):
        with path.open("rb") as data:
            return hashlib.file_digest(data, "sha256").digest()

    if digest(kernel) != digest(expected):
        raise ValueError("Kernel does not match this Cabal build. Rebuild the research package.")
    return info.metadata()
