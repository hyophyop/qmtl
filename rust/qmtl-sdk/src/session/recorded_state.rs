//! Check the declared state units and successive snapshots in one observed prefix.
use super::identifier;
use crate::strategy::composition::state::Seed;
use serde_json::Value;
use std::collections::BTreeMap;

type Slots<'a> = BTreeMap<&'a str, Seed>;

fn seeds(strategy: &Value) -> Option<Slots<'_>> {
    let decision = &strategy["decision"];
    let mut slots = Slots::new();
    if decision["op"].as_str()? == "handle@1" {
        let [name, initial] = decision["state"].as_array()?.as_slice() else {
            return None;
        };
        slots.insert(name.as_str()?, Seed::Flag(initial.as_bool()?));
    } else if let Some(updates) = decision.get("updates") {
        for update in updates.as_array()? {
            let [key, initial, _] = update.as_array()?.as_slice() else {
                return None;
            };
            let name = key.as_str()?;
            if slots
                .insert(name, Seed::read(name, initial).ok()?)
                .is_some()
            {
                return None;
            }
        }
    }
    slots.keys().all(|name| identifier(name)).then_some(slots)
}

fn consistent(slots: &mut Slots<'_>, current: &Value, write: bool) -> Option<()> {
    let values = current["values"].as_object()?;
    if values.len() != slots.len() {
        return None;
    }
    for (name, previous) in slots {
        let next = Seed::read(name, values.get(*name)?).ok()?;
        if std::mem::discriminant(previous) != std::mem::discriminant(&next)
            || (!write && *previous != next)
        {
            return None;
        }
        *previous = next;
    }
    Some(())
}

fn projected(slots: &mut Slots<'_>, current: &Value, row: u64) -> Option<u64> {
    if slots.is_empty() {
        return current.is_null().then_some(0);
    }
    let version = current["version"].as_u64()?;
    if version > row || current.as_object()?.len() != 2 {
        return None;
    }
    consistent(slots, current, version != 0)?;
    Some(version)
}

fn same_units(a: &Slots<'_>, b: &Slots<'_>) -> bool {
    a.len() == b.len()
        && a.iter().zip(b).all(|((x, left), (y, right))| {
            x == y && std::mem::discriminant(left) == std::mem::discriminant(right)
        })
}

/// The sides must agree on every aligned row before the first reported difference.
pub(super) fn first_difference(left: &Value, right: &Value, item: &Value) -> bool {
    let (Some(mut a), Some(mut b)) = (seeds(left), seeds(right)) else {
        return false;
    };
    if item.is_null() {
        return same_units(&a, &b);
    }
    let Some(row) = item["row"].as_u64() else {
        return false;
    };
    if row > 1 && !same_units(&a, &b) {
        return false;
    }
    let same_initial = row > 1 && a == b;
    let (Some(x), Some(y)) = (
        projected(&mut a, &item["left"], row),
        projected(&mut b, &item["right"], row),
    ) else {
        return false;
    };
    // Divergence from an equal predecessor takes one write. Different seeds
    // required a prior write on each side to reach that predecessor.
    row == 1 || (x.abs_diff(y) <= 1 && (x.max(y) > 1 || same_initial))
}

type Outputs<'a> = BTreeMap<&'a str, &'a str>;

fn output_units(strategy: &Value) -> Option<Outputs<'_>> {
    let mut outputs = Outputs::new();
    if let Some(items) = strategy["decision"].get("outputs") {
        if strategy["ir"].as_u64()? != 3 || strategy["decision"]["op"] != "compose@1" {
            return None;
        }
        let items = items.as_array()?;
        if items.is_empty() || items.len() > 32 {
            return None;
        }
        for spec in items {
            let [id, kind, _] = spec.as_array()?.as_slice() else {
                return None;
            };
            let key = id.as_str()?;
            let kind = kind.as_str()?;
            if !identifier(key)
                || key == "buy"
                || !matches!(kind, "bool" | "ticks" | "lots")
                || outputs.insert(key, kind).is_some()
            {
                return None;
            }
        }
    }
    Some(outputs)
}

fn outcome(key: &str, unit: &str, item: &Value) -> Option<()> {
    match item.as_array()?.as_slice() {
        [tag, value] if tag == "emit" => {
            let kind = match Seed::read(key, value).ok()? {
                Seed::Flag(_) => "bool",
                Seed::Price(_) => "ticks",
                Seed::Size(_) => "lots",
            };
            (kind == unit).then_some(())
        }
        [tag, why, end] if tag == "unavailable" => match why.as_str()? {
            "alignment" | "quote" if end.is_null() => Some(()),
            "closed.minute" if end.is_i64() => Some(()),
            _ => None,
        },
        _ => None,
    }
}

fn reported(outputs: &Outputs<'_>, row: &Value) -> Option<()> {
    if outputs.is_empty()
        || !row["judged"].as_bool()?
        || row["intent"] == "withdraw"
        || row["reason"] == "stale_quote"
    {
        return row.get("outputs").is_none().then_some(());
    }
    let actual = row["outputs"].as_object()?;
    if actual.len() != outputs.len() {
        return None;
    }
    for (key, unit) in outputs {
        outcome(key, unit, actual.get(*key)?)?;
    }
    Some(())
}

pub(super) fn reports_match(strategy: &Value, row: Option<&Value>) -> bool {
    output_units(strategy)
        .is_some_and(|units| row.is_none_or(|item| reported(&units, item).is_some()))
}

fn history(strategy: &Value, rows: &[Value], outputs: &Outputs<'_>) -> Option<()> {
    let mut slots = seeds(strategy)?;
    let mut version = 0;
    for row in rows {
        reported(outputs, row)?;
        let state = &row["private"];
        let number = state["version"].as_u64()?;
        let write = number != version;
        if state.as_object()?.len() != 2 || (write && (slots.is_empty() || number != version + 1)) {
            return None;
        }
        consistent(&mut slots, state, write)?;
        version = number;
    }
    Some(())
}

pub(super) fn continuous(strategy: &Value, rows: &[Value]) -> bool {
    let Some(outputs) = output_units(strategy) else {
        return false;
    };
    if rows.is_empty() {
        return true;
    }
    match strategy["ir"].as_u64() {
        Some(2) => rows
            .iter()
            .all(|r| r.get("private").is_none() && r.get("outputs").is_none()),
        Some(3) => history(strategy, rows, &outputs).is_some(),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn state(version: u64, values: Value) -> Value {
        json!({"private":{"version":version, "values":values}})
    }

    #[test]
    fn typed_output_belongs_to_a_judgment_and_its_own_receipt() {
        let program = json!({"ir":3,"decision":{"op":"compose@1","updates":[],
            "outputs":[["n","ticks",["ticks",1]],["ok","bool",["bool",true]]]}});
        let mut row = state(0, json!({}));
        row["judged"] = json!(true);
        row["intent"] = json!("empty");
        row["outputs"] = json!({"n":["emit",["ticks",-3]],"ok":["unavailable","alignment",null]});
        assert!(continuous(&program, std::slice::from_ref(&row)));
        let mut malformed = program.clone();
        malformed["decision"]["outputs"][0] = json!({"n":null,"ticks":null,"z":null});
        assert!(!continuous(&malformed, std::slice::from_ref(&row)));
        assert!(!reports_match(&malformed, Some(&row)));
        for wrong in [
            json!(["emit", ["lots", -3]]),
            json!(["emit", ["ticks", true]]),
            json!(["emit", -3]),
            json!(["unavailable", "alignment", 0]),
            json!(["unavailable", "closed.minute", null]),
            json!(["unavailable", "other", null]),
        ] {
            let mut bad = row.clone();
            bad["outputs"]["n"] = wrong;
            assert!(!continuous(&program, &[bad]));
        }
        row["judged"] = json!(false);
        assert!(!continuous(&program, std::slice::from_ref(&row)));
        row.as_object_mut().unwrap().remove("outputs");
        assert!(continuous(&program, std::slice::from_ref(&row)));
        row["judged"] = json!(true);
        assert!(!continuous(&program, &[row]));
    }

    #[test]
    fn initial_hold_same_value_write_and_repeated_version() {
        let flag = json!({"ir":3, "decision":{"op":"handle@1","state":["ready",false]}});
        let snapshot = |v, x| state(v, json!({"ready":x}));
        assert!(continuous(
            &flag,
            &[
                snapshot(0, false),
                snapshot(1, true),
                snapshot(2, true),
                snapshot(2, true),
            ]
        ));
        for wrong in [
            snapshot(0, true),
            snapshot(2, false),
            state(1, json!({"ready":1})),
            state(1, json!({"ready":["ticks",1]})),
            state(0, json!({"foreign":false})),
            json!({"private":null}),
            json!({}),
        ] {
            assert!(!continuous(&flag, &[wrong]));
        }
        let empty = json!({"ir":3, "decision":{"op":"rule@1", "updates":[]}});
        assert!(continuous(
            &empty,
            &[state(0, json!({})), state(0, json!({}))]
        ));
        assert!(!continuous(&empty, &[state(1, json!({}))]));
        assert!(!continuous(&json!({"ir":2}), &[state(0, json!({}))]));
    }

    #[test]
    fn comparisons_project_empty_state_to_null_but_rows_retain_it() {
        let empty = json!({"ir":3,"decision":{"op":"compose@1"}});
        let older = json!({"ir":2,"decision":{"op":"cross@1"}});
        let flag = json!({"ir":3,"decision":{"op":"handle@1","state":["ready",false]}});
        let snapshot = |v, x| json!({"version":v,"values":{"ready":x}});
        let change = |row, left: Value, right: Value| json!({"row":row,"left":left,"right":right});
        assert!(!continuous(&empty, &[json!({"private":null})]));
        assert!(first_difference(&empty, &older, &Value::Null));
        assert!(!first_difference(&empty, &flag, &Value::Null));
        for plan in [empty, older] {
            let changed = |row, left, v, x| {
                first_difference(&plan, &flag, &change(row, left, snapshot(v, x)))
            };
            assert!(changed(1, Value::Null, 1, true));
            assert!(changed(1, Value::Null, 0, false));
            assert!(!changed(1, json!({"version":1,"values":{}}), 1, true));
            assert!(!changed(1, Value::Null, 2, true));
            assert!(!changed(1, Value::Null, 0, true));
            assert!(!changed(2, Value::Null, 1, true));
            let extra = json!({"version":1,"values":{"ready":true},"other":false});
            assert!(!first_difference(
                &plan,
                &flag,
                &change(1, Value::Null, extra)
            ));
        }
    }

    #[test]
    fn the_first_difference_has_one_common_predecessor() {
        let left = json!({"ir":3,"decision":{"op":"handle@1","state":["ready",false]}});
        let mut right = left.clone();
        let change = |a: u64, b: u64| {
            json!({
                "row":10,
                "left":{"version":a,"values":{"ready":false}},
                "right":{"version":b,"values":{"ready":true}}
            })
        };
        assert!(first_difference(&left, &right, &change(3, 4)));
        assert!(first_difference(&left, &right, &change(0, 1)));
        assert!(!first_difference(&left, &right, &change(3, 5)));
        assert!(!first_difference(&left, &right, &change(9, u64::MAX)));
        right["decision"]["state"][1] = json!(true);
        assert!(!first_difference(&left, &right, &change(0, 1)));
        assert!(!first_difference(&left, &right, &change(1, 1)));
        assert!(first_difference(&left, &right, &change(1, 2)));
    }

    #[test]
    fn parse_declared_units_and_refuse_duplicate_or_incomplete_writes() {
        let cell = json!(["clip", ["lots", 1], []]);
        let snapshot = state(0, json!({"clip":["lots",1]}));
        let valid = |updates: Value| {
            continuous(
                &json!({"ir":3,"decision":{"op":"rule@1", "updates":updates}}),
                std::slice::from_ref(&snapshot),
            )
        };
        assert!(valid(json!([cell])));
        assert!(!valid(json!([cell, cell])));
        assert!(!valid(json!([["clip", ["lots", 1]]])));
        assert!(!valid(json!([["clip", ["ticks", 1], []]])));
        assert!(!valid(json!([["clip", ["lots", 1.0], []]])));
        assert!(!valid(json!([["clip", ["lots", i64::MAX as u64 + 1], []]])));
        assert!(!valid(Value::Null));
    }
}
