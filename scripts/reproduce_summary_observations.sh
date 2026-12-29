#!/usr/bin/env bash
# Rebuild the published snapshots in scratch space. Leave reports there for comparison.
set -euo pipefail
cd "$(dirname "$0")/.."
unset PYTHONPATH UV_PROJECT_ENVIRONMENT CARGO_TARGET_DIR
previous=85ea38468a1e8f9b05ac7b92bddb3ef99628aab4
initial=d4ac8506c1e6b52ad9d1b63dfa095055e56c6121
checked=bacf94add501af68d6befeb004948ec8b36faa67
selected=6f493e80221002b06a00e04705c3fa06c871a99d
m15=6ff6b5353fd2c590c8daca306b6e653275a3e7ee
m27=784ef47d29c119b2d7243da1e637511d3ca72aaf
git diff --exit-code "$previous" "$initial^" -- python rust
git diff --exit-code "$checked" "$selected" -- python
tmp=$(mktemp -d)
printf '%s\n' "$tmp"
for rev in "$previous" "$initial" "$checked" "$selected"; do
  mkdir "$tmp/$rev"
  git archive "$rev" | tar -xf - -C "$tmp/$rev"
done
for rev in "$m15" "$m27"; do
  mkdir "$tmp/$rev"
  git archive "$rev" python | tar -xf - -C "$tmp/$rev"
done
(
  cd "$tmp/$previous"
  cabal build exe:qmtl-kernel
  uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheels"
  uv venv --python 3.11 "$tmp/runtime"
  uv pip install --no-index --python "$tmp/runtime/bin/python" "$tmp"/wheels/*.whl
)
cd "$tmp/$selected"
tools="$tmp/runtime/bin"
for rev in "$previous" "$initial" "$checked" "$selected"; do
  sdk="$tmp/$rev/rust/qmtl-sdk"
  cp scripts/run_command_cost.rs "$sdk/examples/"
  cargo build --release --locked --manifest-path "$sdk/Cargo.toml" \
    --target-dir "$tmp/build-$rev" --example run_command_cost --example verify_world
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/summary_observation_replay.py \
    "$tools" --reader "$tmp/build-$rev/release/examples/verify_world" >"$tmp/replay-$rev.jsonl"
done
cmp "$tmp/replay-$initial.jsonl" "$tmp/replay-$checked.jsonl"
cmp "$tmp/replay-$checked.jsonl" "$tmp/replay-$selected.jsonl"
for rev in "$initial" "$checked"; do
  PYTHONPATH="$PWD:$tmp/$rev/python" uv run --locked python scripts/summary_observation_replay.py \
    "$tools" --sweep >"$tmp/sweep-$rev.jsonl"
done
cmp "$tmp/sweep-$initial.jsonl" "$tmp/sweep-$checked.jsonl"

export PYTHONPATH="$PWD:$PWD/python"
for rev in "$m15" "$m27"; do
  uv run --locked python scripts/summary_observation_history.py "$tools" \
    "$tmp/build-$selected/release/examples/verify_world" "$tmp/$rev/python" \
    >"$tmp/historical-$rev.jsonl"
done
uv run --locked python -m scripts.summary_cost "$tools" \
  "$tmp/$previous" "$tmp/$initial" "$tmp/$checked" >"$tmp/component.jsonl"

for rev in "$initial" "$checked" "$selected"; do
  for order in forward reverse; do
    if [ "$order" = reverse ] && [ "$rev" = "$initial" ]; then continue; fi
    set --
    if [ "$order" = reverse ]; then set -- --reverse; fi
    (
      cd "$tmp/$rev"
      export PYTHONPATH="$PWD/python"
      pairs=384
      if [ "$rev" = "$selected" ]; then
        pairs=1536
      else
        uv run --locked python -m scripts.run_progress_probe --tools "$tools" \
          --before "$tmp/$previous/python/qmtl" --summaries --groups 192 --replays 4096 "$@" \
          >"$tmp/python-$rev-$order.jsonl"
      fi
      uv run --locked python -m scripts.run_command_probe "$tools" \
        "$tmp/build-$previous/release/examples/run_command_cost" \
        "$tmp/build-$rev/release/examples/run_command_cost" --summaries --groups "$pairs" "$@" \
        >"$tmp/rust-$rev-$order.jsonl"
    )
  done
done
wc -l "$tmp"/*.jsonl
printf '%s\n' "$tmp"
