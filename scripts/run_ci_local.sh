#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

export PYTHONDONTWRITEBYTECODE=1
uv run --locked python scripts/check_docs_links.py
DRIFT_STRICT=1 uv run --locked python scripts/check_design_drift.py
uv run --locked python scripts/check_i18n_core_parity.py
uv run --locked python -m pytest -p no:cacheprovider -q -W error tests
site_dir="$(mktemp -d)"
trap 'rm -rf "$site_dir"' EXIT
uv run --locked mkdocs build --strict --site-dir "$site_dir"
cabal build all
cabal test all --test-show-details=direct
bash scripts/check_language.sh
uv run --locked python -m scripts.check_d3_impact
uv run --locked python scripts/check_d3.py
