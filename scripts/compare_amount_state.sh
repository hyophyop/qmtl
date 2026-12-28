#!/usr/bin/env bash
# The two trusted Python revisions share one kernel and simulated inputs.
set -euo pipefail
before=$(git rev-parse --verify --end-of-options "${1:?before}^{commit}")
after=$(git rev-parse --verify --end-of-options "${2:?after}^{commit}")
shift 2
folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
for arm in before after; do
  mkdir "$folder/$arm"
  git archive "${!arm}" python | tar -x -C "$folder/$arm"
done
export PYTHONDONTWRITEBYTECODE=1
PYTHONPATH="$folder/after/python" uv run --locked python -m scripts.amount_state_probe \
  "$(cabal list-bin exe:qmtl-kernel)" "$folder/before/python/qmtl_runtime" "$@"
