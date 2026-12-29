# Checking names and semantics in registered operations

The [independent cases](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/operation_bindings.json) check whether a [registered operation](../architecture/sdk.md) can differ from the function its author wrote. A replacement constructor with the same name and signature can change the price or size. The three declarations in the [authoring guide](../contracts/strategy_authoring.md) keep their names, versions and registration vectors.

## Identifying a difference and registering again

| Case | Result of the author's function | Result with SDK constructors |
| --- | --- | --- |
| Floor −3 ticks divided by 2, then add one tick in the constructor | −1 tick | −2 ticks |
| Both conditions hold at 4 ticks and `Full.bid` adds one lot | 2 lots | 1 lot |
| Treat a present true value as `Missing` | Next state false, empty set | Next state true, 1 lot at 4 ticks |

Both SDKs previously accepted the first two substitutions. A Rust function named `Ok` with the same signature added two ticks. The direct result for the first input was 0 ticks and the declared result was −2 ticks. Python also rejected a valid `Missing` captured from an enclosing function.

- For Python's `unsupported_operation` at stage `operation` and port `source`, check both enclosing scopes and module names. Use the SDK's `Ticks`, `Full` and `Missing` and the built-in `isinstance`. Remove wrappers that point to another function's source and apply `@operation` directly to the intended computation. An empty cell or a name that would require running a custom lookup is rejected.
- For Rust's `E0308`, check that `Ticks` and `Ok` resolve to the SDK and standard library constructors, respectively. Use the SDK's `Full` and `Observed` in handler signatures. Four substituted constructors or types compiled before the change and all four were rejected afterwards. Aliases for the original items passed.
- After the installed Python client rejected three invalid declarations, the registry was unchanged and there were no submission requests. The corrected declarations registered under the same names and versions. The installed Rust client read and registered them again. Both clients agreed on seven floor divisions, four confirmations, six optional inputs including missing observations and three build identifiers. A separate test covers [file exchange and recovery after interruption](operations.md).

Seven of the first 13 Python tests failed. An additional test caught a dynamic namespace executing code during lookup. The converter now rejects that case. It never tests declarations by calling the user's function. Only the tests directly evaluated the counterexamples. These checks cover supported syntax and user-controlled source files. They establish neither general equivalence of arbitrary functions nor protection against changes to the source or SDK at runtime.

## Declaration and execution costs

In the [measurements](https://github.com/hyophyop/qmtl/tree/next/verification/m41-operation-bindings), `initial` compares the original and first implementations, `improved` compares the first and final implementations, and `final` and `rust` compare the original and final implementations. The tables show original → final. On macOS 26.5.2 arm64, each version had 12 warm-up runs per round. The order alternated within pairs, with the opposite order first in round two. Other verification ran concurrently. Each record includes system load under `load`. Each total covers one version in one round.

### Python

Python 3.11.18 ran 1,024 pairs per stage per round. Declaration includes reading the source and serializing the descriptors. Calculation uses previously declared operations. The full path includes declaration, registration bodies and 17 calculations. Each stage includes checking the output bytes and writing and flushing a temporary log of 112, 252 or 1,189 B respectively. Registration bodies matched at 246, 262 and 429 B. This test used no HTTP.

| Python stage | p50 µs | p99 µs | Total ms |
| --- | ---: | ---: | ---: |
| 3 declarations · 1 | 580.500 → 481.833 | 1717.500 → 1324.916 | 705.701 → 577.744 |
| 3 declarations · 2 | 576.250 → 479.042 | 1870.875 → 1656.917 | 717.667 → 600.318 |
| 17 calculations · 1 | 45.500 → 45.375 | 193.541 → 188.417 | 53.660 → 54.256 |
| 17 calculations · 2 | 46.250 → 46.291 | 177.042 → 192.083 | 55.957 → 56.505 |
| Declaration through logging · 1 | 667.833 → 568.750 | 3383.000 → 2192.666 | 895.542 → 733.539 |
| Declaration through logging · 2 | 659.625 → 563.083 | 1391.458 → 1172.084 | 740.609 → 628.660 |

The initial checks added 3.292 and 3.999 µs to median declaration time. The final implementation compares syntax field types and values directly, avoiding string representations of the two trees. It agreed with the earlier syntax check on 1,287 field edits across three functions. Full-path medians fell 14.8% and 14.6% from the original. Calculation-only totals rose in both rounds. In round two of the first-to-final comparison, declaration p99 increased from 1,931.084 to 1,960.875 µs.

### Rust

Each rustc 1.100.1 build used a separate output directory. The four counterexamples first established that the compiler loaded different checks from each build. Each round timed 128 pairs of type checks and metadata generation for the same program with valid declarations. This includes compiler startup and diagnostic capture. Dependency builds and linking are outside the interval.

| Rust stage | p50 ms | p99 ms | Total s |
| --- | ---: | ---: | ---: |
| Type check · 1 | 69.698 → 72.873 | 197.416 → 151.344 | 10.472 → 10.562 |
| Type check · 2 | 66.745 → 67.790 | 123.193 → 124.240 | 9.132 → 9.416 |
| Whole process · 1 | 9.278 → 9.319 | 15.855 → 62.031 | 1.253 → 1.404 |
| Whole process · 2 | 9.014 → 8.967 | 12.484 → 11.194 | 1.178 → 1.166 |

The two optimized executables for the valid program had identical SHA-256 digests. The whole process measurement includes startup, six fixed local responses, checking results, exit and a 653 B log. The health, registry, three registration and request scope exchanges sent 1,022 B and received 1,530 B in HTTP bodies in both versions. In the first round p99 went from 15.855 to 62.031 ms. This variation between identical executables gives no evidence of a runtime speedup from the compile-time checks. No live orders or external market measurements were made.

Files prefixed `fresh-` contain the 22 rows obtained with the commands below in a fresh directory and virtual environment. The Python full-path medians were 674.709 → 575.541 µs and 670.292 → 570.416 µs. Both calculation-only totals fell this time, while both p99s rose. Rust compiler check medians were 69.283 → 71.814 ms and 67.679 → 69.652 ms. Both runs found lower Python declaration costs and higher median Rust type-check time.

## Reproduction

Prepare the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md). Run `bash scripts/check_install.sh` at the repository root to check the current packages. The comparison below requires the commit history and the locked Cargo dependencies in the local cache. It extracts and builds the sources in a new directory and prints its path at the end.

```sh
set -eu
old=c873700b02f05c9a25108f946c142c9e19f869dd
initial=c030a62ca48d5efd836d4e8391b36ef10aa1581f
checked=f7ca8026e89de176230a7dddc073c18337ad5db3
tmp=$(mktemp -d)
mkdir "$tmp/old" "$tmp/initial" "$tmp/checked"
git archive "$old" python/qmtl rust/qmtl-sdk | tar -xf - -C "$tmp/old"
git archive "$initial" python/qmtl | tar -xf - -C "$tmp/initial"
git archive "$checked" | tar -xf - -C "$tmp/checked"
cd "$tmp/checked"
cabal build exe:qmtl-kernel
uv run --locked python scripts/build_research_wheel.py --out "$tmp/wheel"
uv venv --python 3.11 "$tmp/env"
uv pip install --no-index --python "$tmp/env/bin/python" "$tmp"/wheel/*.whl
for variant in old checked
do
  crate="$tmp/$variant/rust/qmtl-sdk"
  client="$crate/examples/binding_client.rs"
  cp rust/qmtl-sdk/checks/operation_bindings.rs "$client"
  cat >>"$client" <<'RS'

fn main() -> Result<()> {
    let path = std::env::args().nth(1).unwrap();
    println!("{}", verify(&path)?);
    Ok(())
}
RS
  cargo build --release --locked --offline -j 3 --manifest-path "$crate/Cargo.toml" \
    --example binding_client --target-dir "$tmp/$variant/target"
done
export PYTHONPATH="$PWD/python"
uv run --locked python -m scripts.operation_registration_probe --tools "$tmp/env/bin" \
  --before "$tmp/old/target/release/examples/binding_client" \
  --checked "$tmp/checked/target/release/examples/binding_client" --pairs 128
PYTHONPATH="$tmp/initial/python:$PWD/python" uv run --locked python \
  -m scripts.operation_binding_probe --before "$tmp/old/python/qmtl" --pairs 1024
for variant in initial old
do
  uv run --locked python -m scripts.operation_binding_probe \
    --before "$tmp/$variant/python/qmtl" --pairs 1024
done
printf '%s\n' "$tmp"
```
