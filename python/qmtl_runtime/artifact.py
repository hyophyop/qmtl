"""Build identity shared by the launcher and every active journal owner."""

import hashlib
from pathlib import Path
import sys


def artifact(kernel: Path) -> str:
    """Fingerprint only executable inputs. Never include runtime credentials."""
    digest = hashlib.sha256()
    digest.update(sys.version.encode())
    root = Path(__file__).parent
    receiver = root / "_bin" / "websockets.zip"
    files = [kernel, *sorted(root.glob("*.py"))]
    if receiver.is_file():
        files.append(receiver)
    for file in files:
        digest.update(file.name.encode() + b"\0")
        with file.open("rb") as data:
            digest.update(hashlib.file_digest(data, "sha256").digest())
    return digest.hexdigest()
