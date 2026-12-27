use qmtl::{
    Failure, Strategy, bid, fill, full, inventory, lots, minutes, on, quote, state, ticks, timer,
};
use serde_json::{Value, json};

fn fixture() -> Value {
    let raw = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../contracts/fixtures/composition.json"
    ))
    .unwrap();
    serde_json::from_slice(&raw).unwrap()
}

#[test]
fn relabelling_an_ir2_template_keeps_the_schema_error() {
    let raw = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../contracts/fixtures/strategy.json"
    ))
    .unwrap();
    let mut case: Value = serde_json::from_slice(&raw).unwrap();
    for template in case["input"]["definitions"]
        .as_object_mut()
        .unwrap()
        .values_mut()
    {
        template["ir"] = json!(3);
        let error = Strategy::read(template.to_string().as_bytes()).unwrap_err();
        assert_eq!(error.error, "unsupported_schema");
        assert_eq!(error.context.unwrap()["port"], "ir");
    }
}

#[test]
fn declarative_and_reconstructed() -> Result<(), Failure> {
    let q = quote("X")?;
    let width = minutes("X")?.closed(30)?.range_ticks();
    let ok = (q.ask() - q.bid()).ge(ticks(5))
        & width.le(ticks(12))
        & (inventory("X")? + lots(1)).le(lots(2));
    let maker30 = on(&q).choose(ok.clone(), full([bid("buy", q.bid(), lots(1))?]), full([]))?;
    let prev = state("previous", false)?;
    let confirmed = on(&q).update(&prev, &ok).choose(
        prev.value() & ok,
        full([bid("buy", q.bid(), lots(1))?]),
        full([]),
    )?;
    let template = Strategy::quotes("X", 5, 12, 2, 1, None)?;
    assert_eq!(maker30.wire(), fixture()["input"]["strategy"]);
    assert_eq!(template.window(30)?, maker30);
    assert_eq!(template.explain()["history"], 60);
    assert_eq!(confirmed.explain()["history"], 30);
    assert_eq!(confirmed.window(31)?.explain()["history"], 31);
    for program in [
        &confirmed,
        &maker30,
        &template.expand()?,
        &maker30.with_events([timer(100)?])?,
        &maker30.with_events([fill("X")?])?,
    ] {
        assert_eq!(&Strategy::read(&program.export()?)?, program);
    }
    let ttl = Strategy::quotes("X", 5, 12, 2, 1, Some(100))?;
    assert_eq!(
        template.expand()?.with_events([timer(100)?, fill("X")?])?,
        ttl.expand()?
    );
    let mut shuffled = maker30.wire();
    shuffled["ports"].as_array_mut().unwrap().reverse();
    assert_eq!(Strategy::read(shuffled.to_string().as_bytes())?, maker30);
    assert_eq!(maker30.window(0).unwrap_err().error, "invalid_size");
    assert_eq!(
        maker30.with_events([fill("Y")?]).unwrap_err().error,
        "foreign_state"
    );
    assert_eq!(
        maker30
            .with_events([fill("X")?, fill("X")?])
            .unwrap_err()
            .error,
        "unsupported_trigger"
    );
    assert_eq!(
        bid("sell", q.bid(), lots(1)).unwrap_err().error,
        "unauthorized_effect"
    );
    assert_eq!(
        bid("buy", q.bid(), lots(0)).unwrap_err().error,
        "invalid_size"
    );
    Ok(())
}

#[test]
fn import_keeps_the_first_rejection_and_its_port() {
    let c = fixture();
    for (i, input) in c["input"]["invalid_at"]
        .as_array()
        .unwrap()
        .iter()
        .enumerate()
    {
        let mut program = c["input"]["strategy"].clone();
        let decision = &mut program["decision"];
        let v = &input[1];
        match input[0].as_str().unwrap() {
            "guard" => decision["output"][1] = v.clone(),
            "output" => decision["output"] = v.clone(),
            "update" => decision["updates"] = json!([v]),
            "double" => decision["updates"] = json!([v, v]),
            "inactive" => decision["output"][3] = v.clone(),
            _ => panic!(),
        }
        let payload = program.to_string();
        let e = Strategy::read(payload.as_bytes()).unwrap_err();
        assert_eq!(
            json!([e.error, e.context.unwrap()["port"]]),
            c["expected"]["invalid_at"][i],
            "{i}"
        );
    }
}

#[test]
fn invalid_versions_and_ports() {
    let c = fixture();
    let mut p = c["input"]["strategy"].clone();
    for (k, v, code) in [
        ("ir", json!(4), "unsupported_schema"),
        ("triggers", json!(["quote", "timer"]), "unsupported_trigger"),
        ("markets", json!(["X", "Y"]), "unsupported_alignment"),
        ("ports", json!([]), "invalid_port"),
    ] {
        let mut m = p.clone();
        m[k] = v;
        assert_eq!(
            Strategy::read(m.to_string().as_bytes()).unwrap_err().error,
            code
        );
    }
    for (v, code) in [
        (json!(["X.ask", "quote.ask", "lots"]), "type_mismatch"),
        (json!(["X.ask", "label.future", "ticks"]), "noncausal_input"),
        (json!(["X.ask", "quote.bid", "ticks"]), "invalid_port"),
        (p["ports"][1].clone(), "duplicate_port"),
    ] {
        p["ports"][0] = v;
        assert_eq!(
            Strategy::read(p.to_string().as_bytes()).unwrap_err().error,
            code
        );
    }
    assert!(Strategy::read(br#"{"ir":3,"ir":4}"#).is_err());
}
