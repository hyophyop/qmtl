#!/usr/bin/env bash
set -euo pipefail
# Named GHC environment. Do not modify the user's default compiler or packages.
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
cd "$dir"
cabal install --lib --with-compiler=ghc-9.14.1 --package-env=liquidhaskell \
  --index-state=2026-12-13T10:35:57Z liquidhaskell-0.9.14.1.2
