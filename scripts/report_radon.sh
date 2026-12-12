#!/usr/bin/env bash
# Findings are informational. A nonzero status means the report is incomplete.
set -euo pipefail

base_ref="${1:-origin/main}"
do_fetch="${2:-1}"
if [[ "$do_fetch" == 1 ]]; then
  git fetch origin main
fi

changes=(--diff-filter=ACMR "$base_ref..." -- '*.py')
if git diff --quiet "${changes[@]}"; then
  echo "No Python changes to report."
  exit 0
fi

for metric in cc mi; do
  echo "Radon $metric (C or worse, report only)"
  git diff --name-only -z "${changes[@]}" |
    xargs -0 uv run --no-project --with radon -m radon "$metric" -s -n C --
done
