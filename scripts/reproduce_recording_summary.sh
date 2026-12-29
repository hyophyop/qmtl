#!/usr/bin/env bash
# Rebuild the readers and replay a single private paper capture on each.
set -euo pipefail
cd "$(dirname "$0")/.."
unset PYTHONPATH UV_PROJECT_ENVIRONMENT CARGO_TARGET_DIR QMTL_KERNEL
umask 077
previous=a3f0d24679b4a0fb87af721fd1a2ba015f7bc319
initial=dafc3d3b7d11e9f0d25fcfb195247f5c9a6d175a
journal=30b2c3b1df712dc79d8af7acd5c1a7ddf35096f3
checked=ee4cd2284a6d3247034cc7d6bedbb1054bd2f213
m15=6ff6b5353fd2c590c8daca306b6e653275a3e7ee
m27=784ef47d29c119b2d7243da1e637511d3ca72aaf
git diff --exit-code "$journal" "$checked" -- rust
git diff --exit-code "$previous" "$initial~2" -- python rust
tmp=$(mktemp -d)
printf '%s\n' "$tmp"
for version in previous initial journal checked; do
  mkdir "$tmp/$version"
  git archive "${!version}" | tar -xf - -C "$tmp/$version"
done
for version in m15 m27; do
  mkdir "$tmp/$version"
  git archive "${!version}" python | tar -xf - -C "$tmp/$version"
done
(
  cd "$tmp/previous"
  cabal build exe:qmtl-kernel
)
QMTL_KERNEL=$(cd "$tmp/previous" && cabal list-bin exe:qmtl-kernel)
export QMTL_KERNEL
cd "$tmp/checked"
sample="$tmp/paper.json"
PYTHONPATH="$PWD:$tmp/previous/python" uv run --locked python \
  scripts/recording_summary_replay.py "$sample" --capture
for version in previous initial checked; do
  sdk="$tmp/$version/rust/qmtl-sdk"
  cp scripts/run_command_cost.rs "$sdk/examples/"
  cargo build --release --locked --manifest-path "$sdk/Cargo.toml" \
    --target-dir "$tmp/build-$version" --example run_command_cost --example verify_world
  export PYTHONPATH="$PWD:$tmp/$version/python"
  for kind in replay related sweep; do
    set -- --reader "$tmp/build-$version/release/examples/verify_world"
    if [ "$kind" = related ]; then set -- "$@" --related; fi
    if [ "$kind" = sweep ]; then set -- --sweep; fi
    uv run --locked python scripts/recording_summary_replay.py "$sample" "$@" \
      >"$tmp/$kind-$version.jsonl"
  done
done
for kind in replay related sweep; do
  cmp "$tmp/$kind-initial.jsonl" "$tmp/$kind-checked.jsonl"
done
for version in m15 m27; do
  uv run --locked python scripts/recording_summary_history.py "$sample" "$tmp/$version/python" \
    "$tmp/build-checked/release/examples/verify_world" >"$tmp/history-$version.jsonl"
done
for order in forward reverse; do
  for pair in initial checked simplify scalar; do
    source=previous
    target="$pair"
    expected=accepted
    if [ "$pair" = simplify ]; then
      source=initial
      target=checked
      expected=invalid_response
    fi
    if [ "$pair" = scalar ]; then
      source=journal
      target=checked
      expected=invalid_response
    fi
    export PYTHONPATH="$PWD:$tmp/$target/python"
    set -- --expect "$expected"
    if [ "$order" = reverse ]; then set -- "$@" --reverse; fi
    uv run --locked python -m scripts.recording_summary_cost "$sample" \
      "$tmp/$source/python/qmtl" "$@" --groups 384 --replays 2048 \
      >"$tmp/python-$pair-$order.jsonl"
    if [ "$pair" = scalar ]; then continue; fi
    uv run --locked python -m scripts.recording_summary_cost "$sample" \
      "$tmp/build-$source/release/examples/run_command_cost" "$@" --groups 768 \
      --rust "$tmp/build-$target/release/examples/run_command_cost" \
      >"$tmp/rust-$pair-$order.jsonl"
  done
done
wc -l "$tmp"/*.jsonl
printf '%s\n' "$tmp"
