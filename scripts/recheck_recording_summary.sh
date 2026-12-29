#!/usr/bin/env bash
# Reuse the private capture and binaries printed by reproduce_recording_summary.sh.
set -euo pipefail
unset UV_PROJECT_ENVIRONMENT
umask 077
cd "${1:?Pass the directory from reproduce_recording_summary.sh}"/checked
tmp=$(cd .. && pwd)
export PYTHONPATH="$PWD:$PWD/python"
mkdir "$tmp/extended"
for order in forward reverse; do
  for pair in checked simplify; do
    set -- "$tmp/paper.json" --groups 2048 --replays 4096
    source=previous
    if [ "$pair" = simplify ]; then
      source=initial
      set -- "$@" --expect invalid_response
    fi
    if [ "$order" = reverse ]; then set -- "$@" --reverse; fi
    uv run --locked python -m scripts.recording_summary_cost "$@" "$tmp/$source/python/qmtl" \
      >"$tmp/extended/python-$pair-$order.jsonl"
    uv run --locked python -m scripts.recording_summary_cost "$@" \
      "$tmp/build-$source/release/examples/run_command_cost" \
      --rust "$tmp/build-checked/release/examples/run_command_cost" \
      >"$tmp/extended/rust-$pair-$order.jsonl"
  done
done
wc -l "$tmp/extended"/*.jsonl
