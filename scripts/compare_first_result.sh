#!/usr/bin/env bash
# Compare two SDK and service revisions with the same in-memory recording.
set -euo pipefail
before=$(git rev-parse --verify --end-of-options "${1:?before}^{commit}")
after=$(git rev-parse --verify --end-of-options "${2:?after}^{commit}")
folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT
export PYTHONDONTWRITEBYTECODE=1
probe() {
  PYTHONPATH="$1/python" uv run --locked python -m scripts.first_result_probe "$folder" "$2"
}
probe "$PWD" prepare
for arm in before after; do
  mkdir "$folder/$arm"
  git archive "${!arm}" python | tar -x -C "$folder/$arm"
done
for batch in 1 2 3 4; do
  order="before after"
  if [[ $batch == 2 || $batch == 3 ]]; then order="after before"; fi
  for arm in $order; do
    probe "$folder/$arm" measure > "$folder/$arm-$batch"
  done
done
probe "$PWD" report
