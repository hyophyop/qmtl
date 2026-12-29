# Running the strategy authoring guide from the beginning

In the [authoring guide](../contracts/strategy_authoring.md), `pair` has no order output yet. Change markets on `revised`, which includes that output. Later blocks reuse earlier conditions and state, so run the examples for one language in one file.

## First evaluation and file comparison

Follow the [local session installation](../getting_started.md) and run the [Python example](https://github.com/hyophyop/qmtl/blob/next/examples/python/authoring_guide.py) and [Rust example](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/authoring_guide.rs) from the repository root. Both use the installed `qmtl-runtime` on this host. An existing output directory is rejected.

```sh
out=$(mktemp -d)
python -I examples/python/authoring_guide.py "$out/python"
cargo run --locked --manifest-path rust/qmtl-sdk/Cargo.toml \
  --example authoring_guide -- "$out/rust"
for declaration in "$out"/python/*.json
do
  cmp "$declaration" "$out/rust/${declaration##*/}"
done
printf '%s\n' "$out"
```

- Each example evaluated `day1@7` once in its own `paper` world. One of six rows was a duplicate, leaving five decisions. The first quote 41 on X produced `empty` with a width of 13 ticks. There was one receipt, one job and zero hypothetical or recorded commands.
- The example world supplies `desk.half_edge` and `desk.confirm_bid`. Only version 1 of `lab.watch` appeared in the additional registrations. No other declarations were submitted. All 15 pairs of named strategy files matched byte for byte. Logs, project IDs and request IDs were excluded from comparison.
- The [independent case](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/authoring_guide.json) checks the first evaluation, target quantities, reuse of the original output, the change from 100 to 51 ms, swapped roles, units of prior values and operation versions. Clearing exported lists left their sources intact. The [example tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_authoring_guide.py) locate each block in order in the executable files. They do not execute Markdown.

## Cost

The `installed` data in the [raw results](https://github.com/hyophyop/qmtl/tree/next/verification/m39-authoring-guide) measures one fresh project per case from process start through evaluation, registration, saving and exit. The runs used a Rust development build and Python 3.11.18. Builds, installation and the check for declining a repeated invocation were outside the timed interval.

| Implementation | Python seconds | Rust seconds | First result B (Python / Rust) |
| --- | ---: | ---: | --- |
| Initial example | 7.447 | 7.837 | 862 / 778 |
| Compact spacing and fixed array | 7.573 | 9.310 | 778 / 778 |
| Assign the result before printing | 8.956 | 9.784 | 778 / 778 |

The strategy files totaled 8,314B in each SDK. Output bytes include the newline. Total runtime increased for both languages. A single invocation under varying host load cannot isolate the effect of the edits.

`paired` measures Python exporting all 15 previously loaded strategies on Mac arm64. Leaf expressions skipped repeated argument checks. Construction establishes type and depth, and a registered operation always has an input expression. The interval includes fresh list construction, checking against the original, logging to a file and flushing with no HTTP. Alternate the leading revision and reverse order in the second round. Each round retains 1,024 pairs after excluding 12 warmup pairs.

| Round | p50 µs | p95 µs | p99 ms | Total ms |
| --- | --- | --- | --- | --- |
| 1 | 190.250 → 183.000 | 292.667 → 333.416 | 31.490 → 14.494 | 908.648 → 657.599 |
| 2 | 186.292 → 178.792 | 203.875 → 194.375 | 1.462 → 6.249 | 496.496 → 829.018 |

Medians fell both times. The second round had higher p99 and total duration. The one-minute load average was about 106 during measurement. Rust export time alone, external service latency and live orders were outside these checks.

## Repeating the checks under lower load

We retained the high-load results and repeated the same 15 exports. The two rounds used the same alternating order, 1,024 pairs each at a one-minute load average of 9.27. See `paired-repeat` for the initial and final implementations.

| Round | p50 µs | p95 µs | p99 µs | Total ms |
| --- | --- | --- | --- | --- |
| 1 | 182.417 → 174.834 | 201.709 → 197.000 | 249.375 → 225.625 | 191.887 → 183.912 |
| 2 | 180.291 → 172.875 | 196.084 → 188.000 | 227.125 → 229.584 | 188.810 → 181.126 |

Each SDK also ran six pairs of the complete example. In odd rounds the initial implementation ran first and Python ran first within each build. Even rounds reversed both orders. Every invocation started a fresh project. The table covers both the retained packages in `installed-repeat` and fresh builds from Git in `installed-rebuilt`. All 15 files and the expected fields of the first evaluation matched across runs. A second invocation against each existing directory was rejected.

| Packages | Language | Median seconds | Total seconds | Pairs faster on final build |
| --- | --- | --- | --- | ---: |
| Retained | Python | 3.0975 → 3.1019 | 19.4826 → 18.9383 | 3/6 |
| Retained | Rust | 2.9649 → 2.9993 | 17.8657 → 18.1174 | 2/6 |
| Rebuilt | Python | 3.1257 → 3.0580 | 18.7451 → 18.5932 | 3/6 |
| Rebuilt | Rust | 2.8811 → 3.0128 | 18.2032 → 18.6656 | 3/6 |

One-minute load averages ranged from 5.98 to 7.76 for the retained packages and 12.80 to 18.13 for the fresh builds. Both export rounds had lower Python medians and totals. Total time for the complete example fell twice for Python and rose twice for Rust. These runs do not establish an overall speedup for both SDKs. These small samples do not support estimating p99 for the complete run.

## Reproduction

In the [development environment](https://github.com/hyophyop/qmtl/blob/next/CONTRIBUTING.md), `bash scripts/check_install.sh` [checks both examples](https://github.com/hyophyop/qmtl/blob/next/scripts/authoring_guide_checks.py) with the built wheel and crate outside the repository. Use the following commands from the same repository to compare export costs.

```sh
repo=$PWD
initial=e0c4c286a765ba4e7b866291c0dc3f67119a28b9
compact=67304db2c96d5642c17a5827be247b2e5e5abb26
checked=c8d08b62330534a57d70904ecda2ac49e1e66039
tmp=$(mktemp -d)
git archive "$initial" python/qmtl | tar -x -C "$tmp"
git worktree add --detach "$tmp/current" "$checked"
git diff "$initial" "$compact" -- python/qmtl/expressions.py
cd "$tmp/current"
PYTHONPATH="$PWD/python" uv run --locked python -m scripts.authoring_guide_probe \
    --before "$tmp/python/qmtl" --pairs 1024
```

In the same shell, build fresh wheels and crates in separate folders, install each pair and compare the complete examples.

```sh
cd "$repo"
git worktree add --detach "$tmp/original" "$initial"
for variant in first result
do
  if [ "$variant" = first ]; then tree="$tmp/original"; else tree="$tmp/current"; fi
  package="$tmp/$variant"
  (
    cd "$tree"
    cabal build exe:qmtl-kernel
    uv run --locked python -m scripts.package_sdk
    uv run --locked python scripts/build_research_wheel.py --out "$package/artifacts"
    uv run --locked python -c 'from pathlib import Path
import sys
from scripts.sdk_conformance import install
install(Path(sys.argv[1]).resolve())' "$package"
    cp examples/python/authoring_guide.py "$package/"
  )
done
uv run --locked python -m scripts.installed_guide_probe "$tmp/first" "$tmp/result"
```
