#!/usr/bin/env bash
# Negative tests require the expected diagnostic, not merely a failed command.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
cp test/compile/haskell/*.hs test/compile/rust/*.rs "$out/"
cd "$out"
check() {
  local want=$1 needle=$2 result=0
  shift 2
  "$@" >log 2>&1 || result=$?
  if [ "$want" != "$result" ] || { [ -n "$needle" ] && ! grep -Fq -- "$needle" log; }; then
    echo "Unexpected outcome $result for $* (wanted $want, $needle)" >&2
    cat log >&2
    exit 1
  fi
  printf '%s  exit=%s  %s\n' "$*" "$result" "$needle"
}
ok() { check 0 "" "$@"; }
reject() { check 1 "$@"; }
ghc_check() { ghc-9.14.1 -package-env - -fforce-recomp -fno-code -i"$root/core" "$@"; }
lh_check() { ghc-9.14.1 -package-env liquidhaskell -fplugin=LiquidHaskell -fforce-recomp -fno-code "$@"; }
ghc-9.14.1 --version
rustc --version
z3 --version
ok ghc_check Control.hs Boundary.hs Complete.hs Distinct.hs Missing.hs Duplicate.hs Escape.hs Remaining.hs OffByOne.hs Partial.hs
reject 'IO Plan' ghc_check Clock.hs
reject 'IO Plan' ghc_check Env.hs
ok ghc_check -XSafe -XNoGeneralizedNewtypeDeriving -Werror=incomplete-patterns Control.hs Boundary.hs Complete.hs Same.hs LinearDistinct.hs CoreSame.hs
reject "safely imported" ghc_check -XSafe -XNoGeneralizedNewtypeDeriving Escape.hs
reject 'not matched: Revoke' ghc_check -Werror=incomplete-patterns Missing.hs
reject 'multiplicity' ghc_check LinearDuplicate.hs
reject 'rigid type variable' ghc_check Mixed.hs
reject 'arising from a use of' ghc_check Coerce.hs
reject 'rigid type variable' ghc_check CoreMixed.hs
reject 'arising from a use of' ghc_check CoreCoerce.hs
reject 'GHC-83865' ghc_check CoreFeature.hs
ok ghc-9.14.1 -v0 Plain.hs -o plain
check 0 '[42,41,42]' ./plain
check 0 'LIQUID: SAFE' lh_check Remaining.hs
cp "$root/core/Qmtl/Execution/Arithmetic.hs" "$out/Arithmetic.hs"
check 0 "LIQUID: SAFE" lh_check Arithmetic.hs
sed "s/= size - done - delta$/= size - done/" Arithmetic.hs > Fault.hs
check 1 "LIQUID: UNSAFE" lh_check Fault.hs
cp "$root/core/Qmtl/Portfolio/Quantity.hs" "$out/Quantity.hs"
check 0 "LIQUID: SAFE" lh_check Quantity.hs
sed "s/(old + delta, free - delta)/(old + delta, free)/" Quantity.hs > Double.hs
check 1 "LIQUID: UNSAFE" lh_check Double.hs
reject 'LIQUID: UNSAFE' lh_check OffByOne.hs
lib() { rustc --edition=2024 --crate-type=lib --emit=metadata "$1"; }
for f in control clock complete distinct remaining off_by_one partial; do ok lib "$f.rs"; done
reject 'E0004' lib missing.rs
reject 'E0382' lib duplicate.rs
reject 'E0521' rustc --edition=2024 mixed.rs
for f in same covariant env; do ok rustc --edition=2024 "$f.rs"; done
check 0 '[42, 42, 42]' ./same
check 0 '[42, 41, 42]' ./covariant
check 0 'Hold' env QMTL_PROBE=0 ./env
check 0 'Submit' env QMTL_PROBE=1 ./env
