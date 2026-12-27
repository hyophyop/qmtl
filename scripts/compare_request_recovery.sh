#!/usr/bin/env bash
# Use the same built kernel and SDK dependencies for the two paper gateways.
set -euo pipefail
cd "$(dirname "$0")/.."
previous=$(git rev-parse --verify --end-of-options "${1:?previous revision}^{commit}")
current=$(git rev-parse --verify --end-of-options "${2:?current revision}^{commit}")
shift 2
for revision in "$previous" "$current"; do
  git diff --exit-code "$revision" -- core app qmtl-core.cabal cabal.project
done
git diff --exit-code "$current" -- python
cabal build exe:qmtl-kernel >&2
sandbox=$(mktemp -d /tmp/qmtl-recovery.XXXXXXXX)
trap 'rm -rf "$sandbox"' EXIT
export PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy
# Package the checked-in Python sources in isolation. Both arms retain the tested
# kernel, QuestDB and transport from this checkout.
uv run --locked python - "$sandbox" "$previous" "$current" <<'PY' >&2
import subprocess
import sys
from pathlib import Path
from scripts.build_research_wheel import build
from scripts.sdk_conformance import install_python

for arm, oid in zip(("previous", "current"), sys.argv[2:], strict=True):
    target = Path(sys.argv[1]) / arm
    target.mkdir(mode=0o700)
    archive = subprocess.check_output(["git", "archive", oid, "python"])
    subprocess.run(["tar", "-x", "-C", str(target)], input=archive, check=True)
    wheel = build(target / "artifacts", sources=target / "python")
    install_python(target, wheel)
PY
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.request_recovery_probe \
  --previous "$sandbox/previous/env/bin" --current "$sandbox/current/env/bin" "$@"
