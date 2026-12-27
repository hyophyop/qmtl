use qmtl::{
    AddV1, AndV1, Failure, GeV1, LeV1, RangeTicksV1, Result, Strategy, SubtractTicksV1, Ticks,
    boolean, lots, minutes, op, operation, quote, ticks,
};
use serde_json::Value;

#[operation("desk.half_edge", version = 1)]
fn half_edge(delta: Ticks) -> Result<Ticks> {
    Ok(Ticks(delta.0.div_euclid(2)))
}

#[test]
fn order_is_by_role_and_units_are_preserved() -> Result<()> {
    let q = quote("X")?;
    let lhs = q.ask();
    let rhs = q.bid();
    let a = op(
        SubtractTicksV1,
        [("lhs", lhs.clone()), ("rhs", rhs.clone())],
        [],
    )?;
    let b = op(
        SubtractTicksV1,
        [("rhs", rhs.clone()), ("lhs", lhs.clone())],
        [],
    )?;
    let c = op(
        SubtractTicksV1,
        [("lhs", rhs.clone()), ("rhs", lhs.clone())],
        [],
    )?;
    assert_eq!(a, b);
    assert_ne!(a, c);
    assert_eq!(c, rhs.clone() - lhs.clone());
    assert_eq!(
        op(&half_edge, [("delta", a)], [])?,
        half_edge.apply(lhs - rhs)
    );
    let invalid = op(&half_edge, [("not_delta", ticks(1))], []).unwrap_err();
    assert_eq!(invalid.error, "invalid_port");
    assert_eq!(invalid.context.unwrap()["port"], "edge");
    for count in [1, 30, 512] {
        let bars = minutes("X")?;
        assert_eq!(
            op(RangeTicksV1, [("bars", bars.clone())], [("count", count)])?,
            bars.closed(count)?.range_ticks()
        );
    }
    assert_eq!(
        op(AddV1, [("rhs", ticks(3)), ("lhs", ticks(1))], [])?,
        ticks(1) + ticks(3)
    );
    assert_eq!(
        op(AddV1, [("lhs", lots(2)), ("rhs", lots(2))], [])?,
        lots(2) + lots(2)
    );
    assert_eq!(
        op(GeV1, [("rhs", lots(3)), ("lhs", lots(1))], [])?,
        lots(1).ge(lots(3))
    );
    assert_eq!(
        op(LeV1, [("rhs", ticks(3)), ("lhs", ticks(1))], [])?,
        ticks(1).le(ticks(3))
    );
    assert_eq!(
        op(AndV1, [("rhs", boolean(true)), ("lhs", boolean(false))], [])?,
        boolean(false) & boolean(true)
    );
    Ok(())
}

#[test]
fn dynamic_port_names_count_and_unknown_file_versions() -> Result<()> {
    let case: Value = serde_json::from_str(
        &std::fs::read_to_string(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../contracts/fixtures/named_inputs.json"
        ))
        .unwrap(),
    )
    .unwrap();
    let check = |i: usize, f: Failure| {
        let want = &case["expected"]["invalid"][i];
        assert_eq!(want[0], f.error);
        assert_eq!(want[1], f.context.unwrap()["port"]);
    };
    for i in [2, 3] {
        let args = &case["input"]["invalid"][i][1];
        let k = |j: usize| args[j][0].as_str().unwrap();
        check(
            i,
            op(SubtractTicksV1, [(k(0), ticks(4)), (k(1), ticks(9))], []).unwrap_err(),
        );
    }
    for i in [7, 9, 10] {
        let arg = &case["input"]["invalid"][i][2][0];
        check(
            i,
            op(
                RangeTicksV1,
                [("bars", minutes("X")?)],
                [(
                    arg[0].as_str().unwrap(),
                    usize::try_from(arg[1].as_u64().unwrap()).unwrap(),
                )],
            )
            .unwrap_err(),
        );
    }
    let e = op(RangeTicksV1, [("time", minutes("X")?)], [("count", 1)]).unwrap_err();
    assert_eq!(e.context.unwrap()["port"], "time");
    for (a, b, code, site) in [
        ("rhs", "rhs", "duplicate_port", "rhs"),
        ("rhs", "left", "invalid_port", "left"),
        ("bad", "worse", "invalid_port", "bad"),
    ] {
        let e = op(SubtractTicksV1, [(a, ticks(1)), (b, ticks(1))], []).unwrap_err();
        assert_eq!(e.error, code);
        assert_eq!(e.context.unwrap()["port"], site);
    }
    let base: Value = serde_json::from_str(
        &std::fs::read_to_string(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../contracts/fixtures/composition.json"
        ))
        .unwrap(),
    )
    .unwrap();
    let bytes = base["input"]["strategy"]
        .to_string()
        .replace("subtractTicks@1", "subtractTicks@2");
    check(0, Strategy::read(bytes.as_bytes()).unwrap_err());
    Ok(())
}
