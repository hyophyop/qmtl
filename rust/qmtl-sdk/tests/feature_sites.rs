use qmtl::{Result, Strategy, boolean, full};
use serde_json::Value;

fn read(form: &Value) -> Result<Strategy> {
    Strategy::read(&serde_json::to_vec(form).unwrap())
}

#[test]
fn editing_moves_the_first_required_call_and_drops_age_and_sharing() -> Result<()> {
    let data = std::fs::read(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../contracts/fixtures/feature_sites.json"
    ))
    .unwrap();
    let case: Value = serde_json::from_slice(&data).unwrap();
    let forms = &case["input"]["examples"];
    let expected = &case["expected"]["uses"];
    for (name, form) in forms.as_object().unwrap() {
        let rule = read(form)?;
        let mut diagnostic = rule.explain();
        assert_eq!(diagnostic["required_features"], expected[name]);
        assert_eq!(&diagnostic["strategy"], form);
        diagnostic["required_features"] = Value::Null;
        assert_eq!(rule.explain()["required_features"], expected[name]);
    }

    let saved = read(&forms["mixed"])?;
    let empty = saved.with_output("buy", full([]))?;
    assert_eq!(
        empty.explain()["required_features"],
        expected["without_output"]
    );
    let mut rule = saved.separate_calls()?;
    for name in ["op", "armed"] {
        let (slot, _) = rule.update_for(name)?;
        rule = rule.replace_update(&slot, boolean(true))?;
    }
    assert_eq!(
        rule.explain()["required_features"],
        expected["constant_updates"]
    );
    assert_eq!(rule.explain()["history"], 0);
    assert_eq!(saved.explain()["history"], 2);
    let mut reverse = forms["mixed"].clone();
    reverse["decision"]["updates"]
        .as_array_mut()
        .unwrap()
        .reverse();
    reverse["ports"].as_array_mut().unwrap().reverse();
    assert_eq!(read(&reverse)?.explain(), saved.explain());
    Ok(())
}
