#!/usr/bin/env bash
# Exercise only installed SDKs, outside this checkout. Assets stay local.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
rust="$root/rust/qmtl-sdk"
scratch=$(mktemp -d /tmp/qmtl-check.XXXXXXXX)
trap 'rm -rf "$scratch"' EXIT
export UV_LINK_MODE=copy
export CARGO_TARGET_DIR="$rust/target"
cabal build exe:qmtl-kernel
(
  cd "$rust"
  cargo fmt --all -- --check
  cargo test --workspace --locked --all-targets
  cargo test --workspace --locked --doc
  cargo clippy --workspace --locked --all-targets -- -D warnings
)
uv run --locked python -m scripts.package_sdk
uv run --locked python scripts/build_research_wheel.py --out "$scratch/artifacts"
uv run --locked python -m scripts.installed_checks "$scratch" "$@"
