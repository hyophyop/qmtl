use qmtl::{
    Expression, Field, Primitive, Registration, Result, Strategy, choose, closed_bar, full, lots,
    on, on_either, partial_bid, quote, ticks, timer, unchanged,
};
use serde_json::{Value, json};

fn fixture() -> Value {
    let bytes = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../contracts/fixtures/event_rules.json"
    ))
    .unwrap();
    serde_json::from_slice(&bytes).unwrap()
}

fn read(raw: &Value) -> Result<Strategy> {
    Strategy::read(&serde_json::to_vec(raw).unwrap())
}

fn denied(raw: &Value, code: &str, port: &str) {
    let bytes = serde_json::to_vec(raw).unwrap();
    let f = Strategy::read(&bytes).unwrap_err();
    assert_eq!(f.error, code);
    assert_eq!(f.context.unwrap()["port"], port);
    assert_eq!(bytes, serde_json::to_vec(raw).unwrap());
}

#[test]
fn typed_events_and_edits_keep_the_other_operands() -> Result<()> {
    let a = Strategy::target("X", 9, 8)?;
    let m = Strategy::cross("X", "Y", 2, 1, 100)?;
    let input = &fixture()["input"];
    let form = &input["forms"];
    for (name, template) in [("A", &a), ("M", &m)] {
        let rule = template.expand()?;
        assert_eq!(rule.wire(), form[name]);
        assert_eq!(rule, read(&form[name])?);
        assert_eq!(rule, rule.expand()?);
        assert!(rule.with_events([timer(10)?]).is_err());
        assert_eq!(rule.explain()["history"], 0);
    }
    let x = quote("X")?;
    let y = quote("Y")?;
    let narrowed = m.with_condition(x.ask().ge(y.bid()))?;
    assert_eq!(narrowed, read(&narrowed.wire())?);
    assert_eq!(narrowed.wire()["ports"].as_array().unwrap().len(), 3);
    assert!(narrowed.with_condition(x.ask().ge(x.bid())).is_err());
    let strict = a.with_condition(closed_bar("X")?.close().ge(ticks(10)))?;
    assert_eq!(strict, Strategy::target("X", 10, 8)?.expand()?);
    let mut goal = form["A"].clone();
    goal["decision"]["output"][3] = json!(["lots", input["edits"]["otherwise_lots"]]);
    assert_eq!(a.with_target_fallback(lots(1))?, read(&goal)?);
    let mut pair = form["M"].clone();
    let price = &mut pair["decision"]["output"][2][2];
    *price = json!([
        "add@1",
        price.take(),
        ["ticks", input["edits"]["improve_ticks"]]
    ]);
    assert_eq!(m.offset_bids(ticks(1))?, read(&pair)?);
    for (l, r) in [
        (Field::Ask, Field::Bid),
        (Field::Bid, Field::Ask),
        (Field::Bid, Field::Bid),
    ] {
        let rule = m.clone().with_prices(l, r)?;
        assert_eq!(read(&rule.wire())?, rule);
        assert_eq!(rule.expand()?, read(&rule.expand()?.wire())?);
    }
    Ok(())
}

#[test]
fn refuse_inactive_invalid_actions_and_unavailable_ports() -> Result<()> {
    let x = quote("X")?;
    let y = quote("Y")?;
    let bar = closed_bar("X")?;
    assert!(
        bar.target(choose(bar.close().ge(ticks(9)), lots(1), lots(-1)))
            .is_err()
    );
    assert!(
        bar.target(choose(x.ask().ge(ticks(1)), lots(1), lots(0)))
            .is_err()
    );
    assert!(
        on(&x)
            .choose(bar.close().ge(ticks(1)), full([]), full([]))
            .is_err()
    );
    assert!(
        on_either(&x, &y, 100)?
            .choose(x.ask().ge(x.bid()), unchanged(), unchanged())
            .is_err()
    );
    assert!(on_either(&x, &x, 1).is_err() && on_either(&x, &y, 0).is_err());
    assert!(
        partial_bid(
            "buy",
            x.bid(),
            choose(y.ask().ge(ticks(1)), lots(1), lots(0))
        )
        .is_err()
    );
    let mut rule = fixture()["input"]["forms"]["M"].clone();
    rule["decision"]["output"][3] = json!(["empty"]);
    denied(&rule, "type_mismatch", "choose.no");
    rule["decision"]["output"][3] = json!(["partial_bid", "sell", ["read", "X.ask"], ["lots", 1]]);
    denied(&rule, "unauthorized_effect", "sell");
    Ok(())
}

#[test]
fn registration_is_an_editable_bounded_tree_with_ordered_ports() -> Result<()> {
    let rule = Strategy::quotes("X", 5, 12, 2, 1, Some(100))?
        .with_operation(Registration::v1(
            "netEdge",
            Expression::Spread.combine(
                Primitive::Subtract,
                Expression::Signal.combine(Primitive::Max, Expression::Constant(0)),
            ),
        )?)?
        .with_prices(Field::Bid, Field::Ask)?;
    let imported = read(&rule.wire())?;
    assert_eq!(rule, imported);
    assert_eq!(imported.registration().unwrap().name(), "netEdge");
    assert!(imported.expand().is_err());
    let mut value = rule.wire();
    value["version"] = value.as_object_mut().unwrap().remove("ir").unwrap();
    value["ports"].as_array_mut().unwrap().reverse();
    assert_eq!(read(&value)?, rule);
    value["ir"] = json!(2);
    denied(&value, "duplicate_field", "ir");
    let mut raw = rule.wire();
    let mut node = json!(["signal"]);
    for _ in 0..8 {
        node = json!(["subtract", node, ["constant", 1]]);
    }
    raw["decision"]["filter"]["ticks"] = node.clone();
    assert_eq!(raw, read(&raw)?.wire());
    raw["decision"]["filter"]["ticks"] = json!(["add", node, ["constant", 1]]);
    denied(&raw, "unsupported_operation", "filter");
    raw["decision"]["filter"]["ticks"] = json!(["constant", 1u64 << 63]);
    denied(&raw, "overflow", "ticks");
    raw = rule.wire();
    raw["ports"][4][1] = json!("label.signal");
    denied(&raw, "noncausal_input", "signal");
    raw = rule.wire();
    raw["decision"]["filter"]["revision"] = json!(2);
    denied(&raw, "no_artifact", "filter");
    Ok(())
}

#[test]
fn reset_selection_is_atomic_and_cannot_outlive_its_timer() -> Result<()> {
    let example: Value =
        serde_json::from_slice(include_bytes!("../../../contracts/fixtures/reactions.json"))
            .unwrap();
    let raw = &example["input"]["declaration"];
    let program = read(raw)?;
    assert_eq!(program.wire(), *raw);
    assert_eq!(program.reset_on_expiry(["cold", "armed"])?, program);
    assert_eq!(
        program.with_events([timer(100)?, qmtl::fill("X")?])?,
        program
    );
    assert_eq!(
        program.reset_on_expiry(["cold"])?.wire()["decision"]["reset_on_expiry"],
        json!(["cold"])
    );
    for (events, port) in [([timer(100)?], "fill"), ([qmtl::fill("X")?], "expiry")] {
        let err = program.with_events(events).unwrap_err();
        assert_eq!(err.error, "unsupported_trigger");
        assert_eq!(err.context.unwrap()["port"], port);
    }
    for (bad, code, port) in [
        (Value::Null, "invalid_port", "reset_on_expiry"),
        (json!(false), "invalid_port", "reset_on_expiry"),
        (json!([1]), "invalid_port", "reset_on_expiry"),
        (json!(["cold", "cold"]), "conflicting_write", "cold"),
        (json!(["alien"]), "foreign_state", "alien"),
        (json!([]), "invalid_port", "reset_on_expiry"),
    ] {
        let mut changed = raw.clone();
        changed["decision"]["reset_on_expiry"] = bad;
        denied(&changed, code, port);
    }
    let x = quote("X")?;
    let armed = qmtl::state("armed", false)?;
    let rule = on(&x)
        .events([timer(100)?])
        .update(&armed, &qmtl::is_fill());
    assert_eq!(
        rule.emit(full([])).unwrap_err().context.unwrap()["port"],
        "fill"
    );
    assert_eq!(program.wire(), *raw);
    Ok(())
}

#[test]
fn market_roles_follow_the_source_even_without_ports() -> Result<()> {
    let m = Strategy::cross("X", "Y", 2, 1, 100)?;
    let (primary, peer) = m.markets();
    assert_eq!((primary, peer), ("X", Some("Y")));
    let swapped = m.with_markets(peer.unwrap(), Some(primary))?;
    assert_eq!(swapped.markets(), ("Y", Some("X")));
    assert_eq!(swapped.with_markets(primary, peer)?, m.expand()?);
    let constant = on(&quote("X")?).emit(full([]))?;
    assert_eq!(constant.wire()["ports"], json!([]));
    let moved = constant.with_markets("Z", None)?;
    assert_eq!(Strategy::read(&moved.export()?)?.markets(), ("Z", None));
    assert_eq!(moved.with_markets("X", None)?, constant);
    let error = Strategy::target("label", 9, 8)?.expand().unwrap_err();
    assert_eq!(error.error, "noncausal_input");
    assert_eq!(error.context.unwrap()["port"], "compare.lhs");
    Ok(())
}
