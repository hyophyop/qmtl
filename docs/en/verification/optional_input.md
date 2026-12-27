# Optional inputs with reasons for absence

We ran the [two SDK declarations](../contracts/strategy_authoring.md) on the same [eleven rows](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/optional_input.json). Only the eligibility condition in `watch` is optional. Both handlers require a price.

| Event | Existing `confirm_bid` | `confirm_observed` |
| --- | --- | --- |
| Rows 1 and 2, quotes 41 and 42 | Two true observations, O8 on row 2 | Same |
| Row 3, quote 43 | Unavailable, retain state version 2 | `["missing","closed.minute",60000]`, state false at version 3, empty set, C9 against O8 |
| Row 5, quote 44 | Unavailable, retain version 2 | Missing bar at the same end, state false at version 4, no second cancel |
| Row 7, quote 45 | False, version 3, C9 against O8 | `["ready",false]`, state false at version 5 |
| Duplicate at row 8 and correction at row 9 | No call | No call |
| Rows 10 and 11, quotes 46 and 47 | Two true observations, final version 5 | Two true observations, final version 7 |

[Comparing the runs](trace_comparison.md) locates the first decision, state and command differences at row 3. The age exceeded the limit by 1ms. O8 requested one lot on X at four ticks. C9 requested cancellation. Neither a cancellation confirmation nor a fill occurred. Separate recordings missing one historical bar or all history located the first absence at −60,000ms and 60,000ms respectively. Required prices, computation faults and two-market alignment remain outside optional handling.

## Installed checks

[Python](https://github.com/hyophyop/qmtl/blob/next/examples/python/optional_input.py) and [Rust](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/optional_input.rs) each registered `lab.watch` version 1. The [installed checks](https://github.com/hyophyop/qmtl/blob/next/scripts/optional_input_checks.py) read the same build and required sites in the other language and rejected conflicting requests. On a recording without historical bars the service stopped with the first call pending or just after applying its reply. Four recoveries in both directions started from zero or one row. Each finished with seven calls and zero issued commands. Rows and commands matched the corresponding uninterrupted evaluation.

Two registrations failed without either operation capability. Two registrations and four synchronous and asynchronous submissions failed with only the optional capability missing. The handshake was the only exchange and no reference was written. [Regression tests](https://github.com/hyophyop/qmtl/blob/next/tests/runtime/test_optional_input.py) checked 128 combinations of seven features, twelve malformed arguments, replies with identical results but different reasons or ends, and local shadowing.

## Calls and transfer costs

In the [paired records](https://github.com/hyophyop/qmtl/tree/next/verification/m27-optional-input), A is the first version. B pins the verified response as bytes. C also skips encoding an outbound request when checking an already applied result. Each handler had identical results, frames, commands and byte counts across the three versions. Changing handlers changes decisions and costs.

| Per eleven rows | Calls | Kernel out / in B | Result B | Stored frames B | World calls | SQLite changes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `confirm_bid` | 5 | 2,200 / 7,343 | 8,693 | 6,765 | 13 | 43 |
| `confirm_observed` | 7 | 2,196 / 7,605 | 9,137 | 7,211 | 13 | 45 |

The [local comparison](https://github.com/hyophyop/qmtl/blob/next/scripts/operation_probe.py) alternated recording owners against one kernel. On macOS arm64 and Python 3.11.18, each path warmed up three times. Timing covered in-memory SQLite creation, execution, recovery checks, comparison, instrumentation, logging and flush. Files a, c and e started with the earlier version. Files b, d and f started with the later one. Each pair switched order. The columns show p50 / p95 / p99 / maximum and total, all in ms.

| File | Pairs | Change | Input | Before | After | Total |
| --- | ---: | --- | --- | --- | --- | ---: |
| a | 512 | A→B | `confirm_bid` | 2.520 / 2.994 / 3.258 / 4.825 | 2.486 / 2.965 / 3.147 / 3.353 | 1329.2→1311.9 |
| a | 512 | A→B | `confirm_observed` | 2.902 / 3.268 / 3.546 / 4.725 | 2.876 / 3.245 / 3.457 / 3.872 | 1517.3→1501.0 |
| b | 512 | A→B | `confirm_bid` | 2.962 / 5.517 / 6.700 / 8.124 | 2.937 / 5.477 / 6.220 / 7.368 | 1857.9→1854.6 |
| b | 512 | A→B | `confirm_observed` | 3.213 / 5.066 / 5.562 / 7.085 | 3.174 / 5.146 / 6.722 / 7.532 | 1736.2→1731.5 |
| c | 768 | B→C | `confirm_bid` | 2.840 / 3.202 / 3.399 / 4.174 | 2.794 / 3.134 / 3.395 / 4.112 | 2187.7→2147.0 |
| c | 768 | B→C | `confirm_observed` | 3.100 / 3.494 / 3.623 / 4.587 | 3.045 / 3.425 / 3.635 / 5.676 | 2398.4→2361.2 |
| d | 768 | B→C | `confirm_bid` | 2.795 / 3.131 / 3.337 / 6.738 | 2.753 / 3.097 / 3.746 / 6.229 | 2152.6→2131.9 |
| d | 768 | B→C | `confirm_observed` | 3.150 / 3.545 / 3.691 / 3.891 | 3.067 / 3.491 / 3.664 / 6.519 | 2420.8→2375.5 |
| e | 1536 | A→C | `confirm_bid` | 2.910 / 5.737 / 10.915 / 14.101 | 2.822 / 5.627 / 9.277 / 14.989 | 5357.2→5193.0 |
| e | 1536 | A→C | `confirm_observed` | 3.314 / 3.838 / 4.617 / 33.130 | 3.218 / 3.679 / 4.228 / 16.292 | 5208.2→4989.6 |
| f | 1536 | A→C | `confirm_bid` | 2.895 / 3.255 / 3.528 / 6.413 | 2.814 / 3.175 / 3.490 / 7.686 | 4465.8→4346.1 |
| f | 1536 | A→C | `confirm_observed` | 3.232 / 3.674 / 4.375 / 8.964 | 3.131 / 3.564 / 4.054 / 7.338 | 5013.0→4852.8 |

Both final rounds reduced p99 and total time. The required path's maximum rose in both. The observed p99 in b and required p99 in d also increased. Another local CI run overlapped parts of the experiment. An in-memory stand-in provided authority. HTTP, durable disk, venue measurement and real orders were excluded. These times cannot establish a strategy deadline.

## Reproduction

Use one kernel in the [service development environment](services.md). The full installed checks run under `bash scripts/run_ci_local.sh`.

```sh
root=$(mktemp -d)
git worktree add --detach "$root/a" 4272927eb96f3b74ad268f20fbcf55afe361568f
git worktree add --detach "$root/b" e9f112850b745ad5d0ac5e44c50c9a718802b9ab
git worktree add --detach "$root/c" 213e761bc0e335386c40d99c72036ecc837a50c1
cd "$root/c"
cabal build exe:qmtl-kernel
kernel=$(cabal list-bin exe:qmtl-kernel)
for trial in a-b-512 b-c-768 a-c-1536
do
  before=${trial%%-*}
  after=${trial#*-}
  for order in '' --reverse
  do
    for mode in required observed
    do
      (cd "$root/${after%-*}" &&
        PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/python:$PWD" \
        uv run --locked python -m scripts.operation_probe "$kernel" \
          --eligibility "$mode" --before "$root/$before/python/qmtl_runtime" \
          --pairs "${trial##*-}" $order)
    done
  done
done
```
