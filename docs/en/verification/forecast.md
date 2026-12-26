# Reproduce training, a decision and its grade

Use the installation from [the first mean](../getting_started.md). This exercise asks what change the available data suggested at 610 ms and how the outcome observed at 655 ms scored that decision. The author supplies the replay clocks and account.

## Open one project in both languages

Run these commands in order at the repository root. Rust resubmits the same IDs and inputs as Python. Each program closes its local services before the other starts.

```sh
umask 077
root=$(mktemp -d /tmp/qmtl-study.XXXXXXXX)
export PATH="$PWD/.qmtl-sdk/bin:$PATH"
.qmtl-sdk/bin/python examples/python/forecast.py local "$root/project" > "$root/python.json"
cargo run --locked --manifest-path rust/qmtl-sdk/Cargo.toml --example forecast -- local "$root/project" > "$root/rust.json"
.qmtl-sdk/bin/python -m json.tool "$root/python.json"
qmtl trace --project "$root/project" --id example-forecast
qmtl-rs trace --project "$root/project" --id example-grade
```

The [Python example](https://github.com/hyophyop/qmtl/blob/next/examples/python/forecast.py) passes `Fit`, `Forecast` and `Grade` to `Session.study`. The [Rust example](https://github.com/hyophyop/qmtl/blob/next/rust/qmtl-sdk/examples/forecast.rs) constructs each request with `Study::fit`, `Study::forecast` and `Study::grade`. Both asynchronous sessions also support `study`. For an [operator-managed gateway](services.md), replace `local "$root/project"` with `connect PROFILE` in each example. Keep the profile supplied by the operator private.

## Find the cause in the output

Read both files as JSON and compare `receipt.run`, `receipt.artifact`, `progress.reference` and `progress.result` for each stage. The three stages should have distinct run IDs. Check these values from the [sample and contract](../contracts/forecast.md).

| Request ID | What to inspect | Expected result |
| --- | --- | --- |
| `example-fit` | Labels and bucket counts in `fit.progress.result` | 10 quotes, 9 labels, last available at 575 ms, completed at 600 ms |
| `example-forecast` | `forecast.progress.trace.input.model` against the fit reference, score and size | 2/3 at one tick, increase from 3 to 8, intent 5, proposed addition 3 |
| `example-grade` | `grade.progress.trace.input.prediction` against the prediction reference, outcome | 650 ms quote applied at 655 ms, rise, squared error 1/9 |

`progress.orders` is empty and both `grant.trade` and `progress.trading` are false. After a partial fill, first check that inventory and remaining orders reflect the same fill sequence.

## Investigate failures and corrections

- Before acceptance, inspect `stage`, `error` and `next`. A delayed label in a feature raises `noncausal_input` even through storage and conversion.
- After acceptance, look up the original ID. If `progress.complete` is false, read `state`, `stage` and `next`. Check inputs and access before selecting another model. For `recovery_required`, preserve the records and check the [journals and their owner](services.md).
- Correct source data under a new version and request IDs. Use the new model and forecast references in sequence. Overwriting one version fails with `source_conflict`. The original reader can inspect an earlier build’s completed results. New calculations require references issued by the current build.

When [source recovery](../contracts/forecast.md) is required, stop writes and compare the preserved original with its checks from the same project. Refilling missing quotes arbitrarily loses the evidence needed to verify the revision. Restore the original evidence, look up the same run and resume incomplete requests with their existing IDs. The [installation test](https://github.com/hyophyop/qmtl/blob/next/scripts/forecast_repair.py) reproduces missing checks, changed checks and a lost result in disposable projects.

The [lineage recovery test](https://github.com/hyophyop/qmtl/blob/next/scripts/study_lineage.py) checks that a grade such as `example-grade` depends on both the forecast and its training. For `research_journal / recovery_required`, inspect [both owners' evidence](../contracts/forecast.md). If only the training confirmation at the Gateway is missing, resume the original fit first. Check that the forecast still has its original reference before running the last command to resume the held grade.

```sh
qmtl resume --project "$root/project" --id example-fit
qmtl-rs trace --project "$root/project" --id example-forecast
qmtl resume --project "$root/project" --id example-grade
```

The [window test](https://github.com/hyophyop/qmtl/blob/next/scripts/forecast_windows.py) commits sequence 10 at 550ms and restarts the service. Submitting sequence 11 at 650ms should return `source_conflict` at `research_time`. The correct 600ms observation then yields a score of 2/3 and a squared error of 1/9. For `recovery_required`, inspect [the originals and checks on both sides of the window](../contracts/forecast.md) first. If the sequence number itself is unreadable, the service holds that entire revision because the damaged interval is unknown. Other series and revisions remain available.

Use these commands to compare the [independent expectations](https://github.com/hyophyop/qmtl/blob/next/contracts/fixtures/forecast.json) and [installation checks in both modes](https://github.com/hyophyop/qmtl/blob/next/scripts/forecast_checks.py). The first checks pure calculations. The second checks installation, restart and the results before and after correction.

```sh
cabal test contracts --test-show-details=direct
bash scripts/check_install.sh
```

The exercise covers one fixed horizon, empirical frequencies and limit proposals. External models, live feed accuracy, predictive performance, live orders and profitability remain unverified. The [B1 exercise](campaign.md) covers recording and review separately.
