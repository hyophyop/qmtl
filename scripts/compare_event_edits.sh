#!/usr/bin/env bash
# Compare the same Python and Rust consumer against two archived SDKs.
set -euo pipefail
cd "$(dirname "$0")/.."
before=${1:?supply baseline revision}
after=${2:?supply candidate revision}
suite=${3:-events}
case "$suite" in events|reactions|named|state|features) ;; *) echo "Expected events, reactions, named, state or features" >&2; exit 2 ;; esac
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export PYTHONDONTWRITEBYTECODE=1
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.event_edit --suite="$suite" "$tmp" 0

build() {
  local folder="$tmp/$1" commit
  commit=$(git rev-parse --verify --end-of-options "$2^{commit}")
  echo "$1 $commit" >&2
  mkdir "$folder"
  git archive "$commit" python rust/qmtl-sdk | tar -x -C "$folder"
  local runner="$folder/rust/qmtl-sdk/examples"
  mkdir -p "$runner/edit_cases"
  cp scripts/event_edit.rs "$runner/"
  cp "scripts/edit_cases/$suite.rs" "$runner/edit_cases/mod.rs"
  CARGO_TARGET_DIR="$folder/target" cargo build --quiet --locked --release \
    --manifest-path "$folder/rust/qmtl-sdk/Cargo.toml" --example event_edit
}
build original "$before"
build candidate "$after"

for i in 1 2 3 4; do
  order="original candidate"
  if [[ $i == 2 || $i == 3 ]]; then order="candidate original"; fi
  for arm in $order; do
    PYTHONPATH="$tmp/$arm/python" uv run --locked python -m scripts.event_edit --suite="$suite" "$tmp" 2112 > "$tmp/py-$arm-$i"
    "$tmp/$arm/target/release/examples/event_edit" "$tmp" 2112 > "$tmp/rs-$arm-$i"
  done
done
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.event_edit --suite="$suite" "$tmp" --report
