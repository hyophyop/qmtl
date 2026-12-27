use qmtl::{
    Failure, Full, Result, Strategy, Ticks, boolean, choose, fill, full, inventory, lots, minutes,
    on, op, operation, quote, state, ticks, timer,
};
use serde_json::{Value, json};

#[operation("desk.confirm_bid", version = 1)]
fn confirm_bid(previous: bool, eligible: bool, price: Ticks) -> Result<(bool, Full)> {
    let desired = if previous && eligible {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((eligible, desired))
}

#[operation("desk.half_edge", version = 1)]
fn half_edge(delta: Ticks) -> Result<Ticks> {
    Ok(Ticks(delta.0.div_euclid(2)))
}

fn base() -> Result<Strategy> {
    let x = quote("X")?;
    let prev = state("previous", false)?;
    on(&x)
        .update(&prev, &boolean(true))
        .choose(prev.value(), full([]), full([]))
}

#[test]
fn expanded_template_remains_available_when_history_and_inputs_change() -> Result<()> {
    let template = Strategy::quotes("X", 5, 12, 2, 1, None)?;
    let source = template.expand()?;
    let buy = source.output_for("buy")?;
    let prev = state("previous", true)?;
    let width = minutes("X")?.closed(7)?.range_ticks().le(ticks(5));
    let added = source.add_update(&prev, width.clone())?;
    let isolated = added.with_output("buy", full([]))?;
    assert_eq!(
        isolated.wire()["ports"],
        json!([["X.minute", "closed.minute", "bars"]])
    );
    assert_eq!(isolated.with_output("buy", buy)?, added);
    let imported = Strategy::read(&isolated.export()?)?;
    let (slot, old) = imported.update_for("previous")?;
    assert_eq!(slot.name(), prev.name());
    assert!(slot.initial());
    assert_eq!(old, width);
    assert_eq!(imported.replace_update(&slot, old)?, isolated);
    let revised =
        imported.replace_update(&state("previous", false)?, inventory("X")?.ge(lots(1)))?;
    assert!(!revised.update_for("previous")?.0.initial());
    assert_eq!(revised.wire()["ports"][0][0], "X.inventory");
    assert_eq!(revised.window(1).unwrap_err().error, "missing_port");
    assert_eq!(source, template.expand()?);
    Ok(())
}

#[test]
fn preserve_other_slots_expiry_and_operation_policy() -> Result<()> {
    let x = quote("X")?;
    let prev = state("previous", false)?;
    let edge = op(&half_edge, [("delta", x.ask() - x.bid())], [])?;
    let source = on(&x)
        .events([fill("X")?, timer(100)?])
        .update(&prev, &edge.ge(ticks(1)))
        .choose(prev.value(), full([]), full([]))?
        .reset_on_expiry(["previous"])?
        .share_calls()?;
    let (slot, expression) = source.update_for(prev.name())?;
    let added = source.add_update(&state("armed", false)?, slot.value())?;
    let revised = added
        .replace_update(&slot, expression.clone() & slot.value())?
        .with_output(
            "buy",
            choose(expression, source.output_for("buy")?, full([])),
        )?;
    assert_eq!(revised.wire()["triggers"], source.wire()["triggers"]);
    for key in ["ttl_ms", "expiry", "reset_on_expiry", "share_calls"] {
        let value = &revised.wire()["decision"][key];
        assert!(!value.is_null());
        assert_eq!(*value, source.wire()["decision"][key]);
    }
    assert_eq!(Strategy::read(&revised.export()?)?, revised);
    assert_eq!(
        source
            .replace_update(&slot, boolean(true))
            .unwrap_err()
            .error,
        "missing_port"
    );
    Ok(())
}

fn error(kind: &str, p: &Strategy) -> Result<Failure> {
    let prev = state("previous", false)?;
    let missing = state("absent", false)?;
    let invalid = match kind {
        "read_missing" => p.update_for("absent").unwrap_err(),
        "replace_missing" => p.replace_update(&missing, boolean(false)).unwrap_err(),
        "add_twice" => p.add_update(&prev, boolean(true)).unwrap_err(),
        "other_output" => p.output_for("sell").unwrap_err(),
        "write_other" => p.with_output("sell", full([])).unwrap_err(),
        "unowned" => p
            .with_output("buy", choose(missing.value(), full([]), full([])))
            .unwrap_err(),
        "other_market" => p
            .replace_update(&prev, quote("Y")?.ask().ge(ticks(2)))
            .unwrap_err(),
        "wrong_update" | "wrong_output" => {
            let mut raw = p.wire();
            if kind == "wrong_update" {
                raw["decision"]["updates"][0][2] = json!(["ticks", 2]);
            } else {
                raw["decision"]["output"] = json!(["unchanged"]);
            }
            Strategy::read(raw.to_string().as_bytes()).unwrap_err()
        }
        _ => {
            let (case, member) = kind.split_once('_').unwrap();
            let q = quote("X")?;
            let source = match case {
                "close" => Strategy::target("X", 9, 8)?.expand()?,
                "partial" => Strategy::cross("X", "Y", 2, 1, 100)?.expand()?,
                "handler" => {
                    on(&q).handle(confirm_bid, &prev, (&boolean(true), q.bid()), ["buy"])?
                }
                _ => unreachable!(),
            };
            match member {
                "output" => source.with_output("buy", full([])).unwrap_err(),
                "update" => source.add_update(&prev, boolean(true)).unwrap_err(),
                _ => unreachable!(),
            }
        }
    };
    Ok(invalid)
}

#[test]
fn edit_and_import_rejections_have_independent_reasons_and_sites() -> Result<()> {
    let raw = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../contracts/fixtures/state_edit.json"
    ))
    .unwrap();
    let fixture: Value = serde_json::from_slice(&raw).unwrap();
    let original = base()?;
    let bytes = original.export()?;
    for case in fixture["expected"]["invalid"].as_array().unwrap() {
        let e = error(case[0].as_str().unwrap(), &original)?;
        assert_eq!(e.error, case[1], "{case}");
        assert_eq!(e.context.unwrap()["port"], case[2], "{case}");
        assert_eq!(original.export()?, bytes);
    }
    Ok(())
}

#[test]
fn capacity_prevents_new_names_but_allows_replacement() -> Result<()> {
    let mut p = base()?;
    for i in 0..31 {
        p = p.add_update(&state(&format!("flag{i}"), false)?, boolean(true))?;
    }
    assert_eq!(
        p.add_update(&state("extra", false)?, boolean(true))
            .unwrap_err()
            .error,
        "buffer_limit"
    );
    assert_ne!(p.replace_update(&state("flag7", true)?, boolean(false))?, p);
    Ok(())
}
