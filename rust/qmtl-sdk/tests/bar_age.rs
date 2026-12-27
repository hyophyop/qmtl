use qmtl::{RangeTicksV2, Result, Strategy, full, minutes, on, op, quote, ticks};
use serde_json::{Value, json};

#[test]
fn bounded_windows_keep_parameters_after_import_and_reject_bad_shapes() -> Result<()> {
    let q = quote("X")?;
    for (count, age) in [(1, 0), (2, 62_000), (512, i64::MAX as u64)] {
        let bars = minutes("X")?;
        let width = bars.closed(count)?.allow_previous(age)?.range_ticks();
        for params in [
            [("count", count as u64), ("max_age_ms", age)],
            [("max_age_ms", age), ("count", count as u64)],
        ] {
            assert_eq!(op(RangeTicksV2, [("bars", bars.clone())], params)?, width);
        }
        let strategy = on(&q).choose(width.le(ticks(8)), full([]), full([]))?;
        let imported = Strategy::read(&strategy.export()?)?;
        let revised = imported.window(3)?;
        let term = &revised.wire()["decision"]["output"][1][1];
        assert_eq!(*term, json!(["rangeTicks@2", ["read", "X.minute"], 3, age]));
        assert_eq!(revised.window(count)?, strategy);
        assert_eq!(imported, strategy);
    }
    let mut raw = on(&q)
        .choose(
            minutes("X")?
                .closed(2)?
                .allow_previous(62000)?
                .range_ticks()
                .le(ticks(8)),
            full([]),
            full([]),
        )?
        .wire();
    for bad in [
        Value::Null,
        json!(-1),
        json!(true),
        json!([]),
        json!(i64::MAX as u64 + 1),
    ] {
        raw["decision"]["output"][1][1][3] = bad;
        let failure = Strategy::read(raw.to_string().as_bytes()).unwrap_err();
        assert_eq!(failure.error, "invalid_size");
        assert_eq!(failure.context.unwrap()["port"], "max_age_ms");
    }
    raw["decision"]["output"][1][1]
        .as_array_mut()
        .unwrap()
        .pop();
    let failure = Strategy::read(raw.to_string().as_bytes()).unwrap_err();
    assert_eq!(failure.error, "missing_port");
    assert_eq!(failure.context.unwrap()["port"], "max_age_ms");
    Ok(())
}

#[test]
fn ages_are_inclusive_and_must_fit_the_ir() -> Result<()> {
    let bars = minutes("X")?;
    for (params, code, port) in [
        ([("count", 2), ("count", 2)], "duplicate_port", "count"),
        ([("count", 2), ("age", 1)], "invalid_port", "age"),
        ([("limit", 0), ("count", 2)], "invalid_port", "limit"),
        (
            [("max_age_ms", 0), ("max_age_ms", 1)],
            "duplicate_port",
            "max_age_ms",
        ),
        ([("count", 0), ("max_age_ms", 0)], "invalid_size", "count"),
        ([("count", 513), ("max_age_ms", 1)], "invalid_size", "count"),
        (
            [("count", 2), ("max_age_ms", u64::MAX)],
            "invalid_size",
            "max_age_ms",
        ),
    ] {
        let err = op(RangeTicksV2, [("bars", bars.clone())], params).unwrap_err();
        assert_eq!(err.error, code);
        assert_eq!(err.context.unwrap()["port"], port);
    }
    let err = bars
        .closed(2)?
        .allow_previous(i64::MAX as u64 + 1)
        .unwrap_err();
    assert_eq!(err.context.unwrap()["port"], "max_age_ms");
    Ok(())
}
