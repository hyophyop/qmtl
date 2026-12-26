#!/usr/bin/env bash
# Pinned upstream release. Extract only the module used by the private server.
set -euo pipefail
dest=${1:?supply an installation directory}
version=9.4.3
name="questdb-$version-no-jre-bin.tar.gz"
digest=7fc11a03b8e2ab85314226b7b10bed54dfefe1d87c7ec836e85c8ad6175e7d5c
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
gh release download "$version" --repo questdb/questdb --pattern "$name" --dir "$scratch"
printf '%s  %s\n' "$digest" "$scratch/$name" | shasum -a 256 -c -
member="$(tar -tzf "$scratch/$name" | grep -E '(^|/)questdb\.jar$')"
test -n "$member"
tar -xOzf "$scratch/$name" "$member" > "$scratch/questdb.jar"
test -s "$scratch/questdb.jar"
mkdir -p "$dest"
install -m 0644 "$scratch/questdb.jar" "$dest/questdb.jar"
notice="$(tar -tzf "$scratch/$name" | grep -E '(^|/)THIRD_PARTY_LICENSES\.txt$')"
tar -xOzf "$scratch/$name" "$notice" > "$scratch/THIRD_PARTY_LICENSES.txt"
test -s "$scratch/THIRD_PARTY_LICENSES.txt"
install -m 0644 "$scratch/THIRD_PARTY_LICENSES.txt" "$dest/THIRD_PARTY_LICENSES.txt"
